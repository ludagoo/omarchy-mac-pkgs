#!/bin/bash
# smartroom-release builds from a pinned ludagoo/smartroomcontrollerfirmware commit;
# this fork carries only the recipe. Sources the PKGBUILD against a staged firmware
# checkout and runs prepare, check and package. Offline, no makepkg.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
root=$(cd -- "$here/../.." && pwd)
recipe=$root/smartroom/pkgbuilds/smartroom-release/PKGBUILD
fail() { echo "FAIL smartroom-release recipe: $*" >&2; exit 1; }

if [[ -e $root/smartroom-release ]]; then
  fail "smartroom-release/ is back in this fork; its source and tests live in smartroomcontrollerfirmware"
fi
[[ -f $recipe ]] || fail "no recipe at $recipe"
echo "ok - no smartroom-release/ copy in this fork"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# The recipe refuses to parse without the pinned commit and its date.
for missing in SMARTROOM_FIRMWARE_COMMIT SMARTROOM_FIRMWARE_DATE; do
  if (export SMARTROOM_FIRMWARE_COMMIT=0 SMARTROOM_FIRMWARE_DATE=0; unset "$missing"; source "$recipe") 2>/dev/null; then
    fail "the recipe parses without $missing"
  fi
done
echo "ok - the recipe requires SMARTROOM_FIRMWARE_COMMIT and SMARTROOM_FIRMWARE_DATE"

# A staged firmware checkout: every file the package installs, plus the test entrypoint.
firmware=$work/src/smartroomcontroller-firmware
files=(
  "0755 usr/bin/smartroom-release"
  "0644 usr/share/smartroom/release-carry.list"
  "0644 usr/lib/systemd/system/smartroom-release-health.service"
)
for entry in "${files[@]}"; do
  path=${entry#* }
  mkdir -p "$firmware/overlay/${path%/*}"
  echo "overlay $path" >"$firmware/overlay/$path"
done
mkdir -p "$firmware/docs" "$firmware/test/smartroom-release"
echo "docs smartroom-release.md" >"$firmware/docs/smartroom-release.md"
echo "firmware LICENSE" >"$firmware/LICENSE"
printf '#!/bin/bash\ntouch "%s"\n' "$work/check-ran" >"$firmware/test/smartroom-release/all"
chmod +x "$firmware/test/smartroom-release/all"
git -C "$firmware" init -q
git -C "$firmware" add -A
git -C "$firmware" -c user.name=test -c user.email=test@example.invalid commit -qm staged
commit=$(git -C "$firmware" rev-parse HEAD)

parse() {
  SMARTROOM_FIRMWARE_COMMIT=$commit SMARTROOM_FIRMWARE_DATE=20261129 source "$recipe" || return
  srcdir=$work/src
  pkgdir=$work/pkg
}

(parse) || fail "the recipe does not parse"
(
  parse
  [[ $pkgver == "20261129" ]] || fail "pkgver is $pkgver, not SMARTROOM_FIRMWARE_DATE"
  [[ $url == "https://github.com/ludagoo/smartroomcontrollerfirmware" ]] || fail "url is $url"
  [[ ${source[0]} == "smartroomcontroller-firmware::git+https://github.com/ludagoo/smartroomcontrollerfirmware.git#commit=$commit" ]] ||
    fail "default source is ${source[0]}"
)
(
  SMARTROOM_FIRMWARE_REPO=file:///mirror/firmware.git parse
  [[ ${source[0]} == "smartroomcontroller-firmware::git+file:///mirror/firmware.git#commit=$commit" ]] ||
    fail "SMARTROOM_FIRMWARE_REPO does not set the source: ${source[0]}"
)
echo "ok - source is the pinned firmware commit; SMARTROOM_FIRMWARE_REPO overrides the repository"

(parse; prepare) || fail "prepare refuses the pinned commit"
if (parse; _commit=0000000000000000000000000000000000000000; prepare) 2>/dev/null; then
  fail "prepare accepts a checkout at another commit"
fi
echo "ok - prepare checks the checkout is at the pinned commit"

(parse; check) || fail "check failed"
[[ -f $work/check-ran ]] || fail "check does not run test/smartroom-release/all"
echo "ok - check runs the firmware's test/smartroom-release/all"

(parse; package) || fail "package failed"
pkg=$work/pkg
for entry in "${files[@]}"; do
  mode=${entry%% *}
  path=${entry#* }
  [[ -f $pkg/$path ]] || fail "package does not install /$path"
  [[ $(stat -c %a "$pkg/$path") == "${mode#0}" ]] || fail "/$path is mode $(stat -c %a "$pkg/$path"), not $mode"
  [[ $(cat "$pkg/$path") == "overlay $path" ]] || fail "/$path is not overlay/$path"
done
[[ $(cat "$pkg/usr/share/doc/smartroom-release/README.md") == "docs smartroom-release.md" ]] ||
  fail "README.md is not docs/smartroom-release.md"
[[ $(stat -c %a "$pkg/usr/share/doc/smartroom-release/README.md") == "644" ]] || fail "README.md is not 0644"
[[ $(cat "$pkg/usr/share/licenses/smartroom-release/LICENSE") == "firmware LICENSE" ]] ||
  fail "LICENSE is not the firmware's LICENSE"
[[ $(stat -c %a "$pkg/usr/share/licenses/smartroom-release/LICENSE") == "644" ]] || fail "LICENSE is not 0644"
link=$pkg/usr/lib/systemd/system/sysinit.target.wants/smartroom-release-health.service
[[ -L $link && $(readlink "$link") == "../smartroom-release-health.service" ]] ||
  fail "sysinit.target.wants/smartroom-release-health.service is not a link to ../smartroom-release-health.service"
retired=(
  usr/local/sbin/smartroom-legacy-paths
  usr/local/sbin/smartroom-migrate-controller
  usr/local/lib/smartroom/controller_legacy.py
  usr/lib/systemd/system/smartroom-legacy-paths.service
  usr/lib/systemd/system/sysinit.target.wants/smartroom-legacy-paths.service
)
for path in "${retired[@]}"; do
  if [[ -e $pkg/$path || -L $pkg/$path ]]; then
    fail "package still installs /$path"
  fi
done
expected=$(( ${#files[@]} + 3 ))
installed=$(find "$pkg" ! -type d | wc -l)
(( installed == expected )) || fail "package installs $installed paths, expected $expected"
echo "ok - package installs the 3 overlay files, README.md, LICENSE and the health sysinit.target.wants link"
echo "ok - package does not install the retired legacy shims"
