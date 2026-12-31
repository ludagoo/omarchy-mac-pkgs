#!/bin/bash
set -euo pipefail
source "$(dirname "$0")/base-test.sh"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# The drop-in gates aurora-fido.service on the owner's Touch ID agreement and
# /dev/sep-key, and orders it after the Secure Enclave loader and activation.
"$ROOT/install" "$work/root"
units=$work/root/usr/lib/systemd/system
dropin=$units/aurora-fido.service.d/50-omarchy-mac-touchid.conf
[[ -f $dropin ]] || fail 'the aurora-fido drop-in is staged'
grep -Fxq 'ConditionPathExists=/etc/omarchy-mac/touchid-on' "$dropin" &&
  grep -Fxq 'ConditionPathExists=/dev/sep-key' "$dropin" ||
  fail "the drop-in gates aurora-fido on the owner's record and /dev/sep-key"
grep -Fxq 'Wants=omarchy-mac-touchid-wait.service omarchy-mac-touchid-activate.service' "$dropin" &&
  grep -Fxq 'After=omarchy-mac-touchid-load.service omarchy-mac-touchid-wait.service omarchy-mac-touchid-activate.service' "$dropin" ||
  fail 'the drop-in orders aurora-fido after Touch ID load, wait, and activation'
pass 'the aurora-fido drop-in is staged with the right conditions and ordering'

if command -v systemd-analyze >/dev/null && systemd-analyze condition --help >/dev/null 2>&1; then
  conditions=$(grep '^ConditionPathExists=' "$dropin")
  agreed=$work/condition/touchid-on
  sep_key=$work/condition/sep-key
  mkdir -p "$work/condition"
  check_condition() {
    local list=${conditions//\/etc\/omarchy-mac\/touchid-on/$agreed}
    list=${list//\/dev\/sep-key/$sep_key}
    mapfile -t list <<<"$list"
    systemd-analyze condition "${list[@]}" >/dev/null 2>&1
  }
  touch "$agreed"
  ! check_condition || fail 'without /dev/sep-key the condition skips aurora-fido'
  touch "$sep_key"
  check_condition || fail 'with both touchid-on and /dev/sep-key the condition passes'
  rm "$agreed"
  ! check_condition || fail 'without touchid-on the condition skips aurora-fido'
  pass 'the aurora-fido drop-in conditions require both touchid-on and /dev/sep-key'
fi

if command -v systemd-analyze >/dev/null; then
  stub_systemd_boot_targets "$work/root"
  mkdir -p "$work/root/usr/bin" "$work/root/usr/lib/aurora-fido"
  for command in omarchy-hw-apple-silicon modprobe udevadm sh; do
    printf '#!/bin/sh\nexit 0\n' >"$work/root/usr/bin/$command"
    chmod +x "$work/root/usr/bin/$command"
  done
  printf '#!/bin/sh\nexit 0\n' >"$work/root/usr/lib/aurora-fido/aurora-fidod"
  chmod +x "$work/root/usr/lib/aurora-fido/aurora-fidod"
  cat >"$units/aurora-fido.service" <<'EOF'
[Unit]
Description=Touch ID security key (FIDO2/U2F)

[Service]
Type=simple
ExecStart=/usr/lib/aurora-fido/aurora-fidod

[Install]
WantedBy=multi-user.target
EOF
  systemd-analyze --root="$work/root" verify --man=no /usr/lib/systemd/system/aurora-fido.service 2>"$work/verify" ||
    fail 'systemd accepts aurora-fido.service with the drop-in' "$(cat "$work/verify")"
  pass 'systemd accepts aurora-fido.service with the drop-in'
fi

# disable-fingerprint stops aurora-fido.service when systemd is running, and
# skips systemctl when no systemd runtime directory exists.
fixture=$work/fixture
mkdir -p "$fixture/bin" "$fixture/etc" "$fixture/run" "$fixture/systemd"
printf '#!/bin/sh\nexit 0\n' >"$fixture/bin/omarchy-hw-apple-silicon"
printf '#!/bin/sh\nexit 1\n' >"$fixture/bin/options-stub"
printf '#!/bin/sh\nexit 0\n' >"$fixture/bin/pam-stub"
printf '#!/bin/sh\necho "$@" >>"%s"\nexit 0\n' "$fixture/systemctl-calls" >"$fixture/bin/systemctl"
chmod +x "$fixture/bin/"*

entry=$work/disable-fingerprint
sed -e "s|/run/omarchy-mac/touchid|$fixture/run/touchid|g" \
  -e "s|/etc/omarchy-mac/touchid-on|$fixture/etc/touchid-on|g" \
  -e "s|/usr/lib/omarchy-mac/touchid-options|$fixture/bin/options-stub|g" \
  -e "s|/usr/lib/omarchy-mac/touchid-pam|$fixture/bin/pam-stub|g" \
  -e "s|/etc/modprobe.d/omarchy-mac-touchid.conf|$fixture/etc/modprobe.conf|g" \
  -e "s|/usr/lib/firmware/updates/|$fixture/firmware/updates/|g" \
  -e "s|flock -w 300|flock -w 0|" "$ROOT/entrypoints/disable-fingerprint" >"$entry"
chmod +x "$entry"

touch "$fixture/etc/touchid-on"
: >"$fixture/systemctl-calls"
PATH="$fixture/bin:$PATH" OMARCHY_MAC_SYSTEMD_RUN=$fixture/systemd "$entry" >/dev/null 2>&1 ||
  fail 'disable-fingerprint succeeds when stopping aurora-fido.service'
grep -Fxq 'stop aurora-fido.service' "$fixture/systemctl-calls" ||
  fail 'disable-fingerprint stops aurora-fido.service when systemd is running' "$(cat "$fixture/systemctl-calls")"

touch "$fixture/etc/touchid-on"
: >"$fixture/systemctl-calls"
PATH="$fixture/bin:$PATH" OMARCHY_MAC_SYSTEMD_RUN=$fixture/no-systemd "$entry" >/dev/null 2>&1 ||
  fail 'disable-fingerprint succeeds without a running systemd'
[[ ! -s $fixture/systemctl-calls ]] ||
  fail 'disable-fingerprint skips systemctl when systemd is not running' "$(cat "$fixture/systemctl-calls")"
pass 'disable-fingerprint stops aurora-fido.service only when systemd is running'
