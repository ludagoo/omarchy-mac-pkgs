# smartroom-release

Update a SmartRoom room (Apple Silicon Studio or Intel Mini) to a new release as
a trial. The room keeps the new release only if it proves healthy. If it does not,
the room comes back on the previous release by itself, with nobody there.

One tool handles both Studio and Mini lines. The Mini's older pacman/snapshot
update path is left in place for factory restore; Room Controller
status/list/restore go through this tool.

**Studio:** aura-try + Limine one-shot (U-Boot efivars) + Apple watchdog.  
**Mini:** Limine one-shot (NVRAM) + iTCO_wdt/softdog; health service feeds
`/dev/watchdog`. Keep the last 5 good releases on disk.

**Old Mini migrate:** `smartroom-release migrate-check` then `migrate RELEASE`
(or `bin/smartroom-release-migrate-bootstrap` over SSH). Installs the release
beside the live `@`, arms a trial, keeps `@` until `confirm-migration`.

**Room Controller path migration:** `smartroom-migrate-controller` and
`lib/controller_legacy.py` move a Room Controller package that already ships the
`smartroom_controller` module off the pre-rename unit/directory/config paths
(both during `stage` on the trial root and live at boot). While a box still runs
an unrenamed package, image drop-ins are mirrored into the pre-rename unit
drop-in directory and cleaned up once migrated.

**Pending hand-change hold:** `stage` / `update` checks
`/var/lib/smartroom/integrity/hand-changes-pending.json` (and the legacy
`/var/lib/smartroomos/integrity/hand-changes-pending.json` fallback) before
staging. Any unacknowledged pending entry—or malformed/unreadable JSON
(fail-closed)—refuses the update with reason `hand-changes`.

## What a release is

One tested image: a btrfs root and the boot files that start it.

Studio:
```
manifest.json / manifest.json.sig / root.btrfs.zst
m1n1/boot.bin
EFI/Linux/omarchy_linux-aurora.efi
```

Mini (`"line": "mini"` in the manifest; UKI only):
```
manifest.json / manifest.json.sig / root.btrfs.zst
EFI/Linux/smartroomos_linux-t2.efi
```

```json
{"schema": 1, "id": "2026.11.21-1", "created": "2026-11-21T00:00:00Z", "parent": null,
 "root": {"file": "root.btrfs.zst", "sha256": "...", "size": 123},
 "boot": [{"role": "stage2", "path": "m1n1/boot.bin", "sha256": "...", "size": 123},
          {"role": "uki", "path": "EFI/Linux/omarchy_linux-aurora.efi", "sha256": "...", "size": 123}]}
```

Paths in a manifest must be relative and stay inside the release. The signature
is required (key: `/usr/share/smartroom/release-keyring.gpg`); `--unsigned`
exists for development and is recorded in the state. A URL must be https.

The room's channel is `<ESP>/smartroom-release/channel.json` (beside `state.json`, outside every root). No file means production, which trusts only the production keyring. `"channel": "dev"` also trusts `/usr/share/smartroom/release-keyring-dev.gpg` (a different key) and pins the marked home root so keep-5 does not prune it. `channel production` drops that trust at once. `channel return <id> --reboot` restores the kept home root.

### Rollout orders

A production release reaches a production room through a signed **rollout order** (JSON, with a detached `ORDER.sig`): first a canary order that names the canary rooms, then a fleet order for every production room of the line. The fleet order can be made only from the signed canary order, and its window opens no earlier than the canary window's start plus `soakHours`. `rollout check ORDER [--room ID] [--at TIME]` verifies the order with `release-keyring.gpg` only. It never uses the dev keyring, even on a dev room. It answers `apply` with a reason: `server-role`, `other-line`, `not-production`, `already`, `older`, `not-canary`, `scheduled`, `expired` or `apply`. It installs nothing. On `apply` the Room Controller runs `update`. Orders are made and signed (at a passphrase prompt, with the production key) by the firmware repository's `bin/smartroom-rollout` and `bin/smartroom-production-sign`. Its `docs/production-rollout.md` has the schema.

A release is made only by `smartroom-release build-release`, and only from a root that passes the root invariant (below). It writes nothing and signs nothing when the root fails, and it removes an older `manifest.json` and `.sig` from `--out` first.

- From an image (the Studio release build, installer `smartroom/release-pack`): `smartroom-release build-release --id ID --out DIR --source-path MOUNTED_IMAGE/@ --line studio --uki-from UKI --boot-from BOOT_BIN [--source-info firmware=COMMIT ...] [--sign-key FPR]`, as root on the build host.
- From a room that runs the image you want to ship: `smartroom-release build-release --id ID --out DIR [--sign-key FPR]`. It snapshots the root, sends it, and copies the room's `m1n1/boot.bin` and UKI.

Never assemble a release root by hand or by a job script (patching an older root, `rsync -a` from a checkout): on 2026-11-24 that shipped `2026.11.24-studio-edge` and `-edge-b` with about 200 system paths owned by the Room Controller user.

## The root invariant (`check-root`)

`smartroom-release check-root [ROOT] [--json]` checks a root directory, a `root.btrfs.zst` (read without privileges), or the running room (`/`). It fails on:

- `login-owner`: a path whose uid or gid is a login id (1000 and up, except 65534);
- `rc-owner`: a path owned by `smartroomcontroller`, looked up by name in the root's `/etc/passwd` and `/etc/group`;
- `system-owner`: a path under `/etc`, `/usr` or `/opt` whose owner is not root (system groups are fine);
- `system-dir`: `/`, `/etc`, `/usr`, any direct child of `/usr`, `/etc/sudoers`, `/etc/sudoers.d` or a file in it that is not `root:root`, or is writable by group or other;
- `sudoers-mode`: `/etc/sudoers` or a file in `/etc/sudoers.d` with a mode bit beyond `0440` (what plain `visudo -c` enforces);
- `sudoers-missing` and `visudo` (`visudo -c` on the root's sudoers and sudoers.d);
- `unreadable`: a path it cannot list or stat, or, in a stream, a sudoers, passwd or group file whose contents the stream does not carry (no data, a shared copy or an encoded write). An empty sudoers would pass `visudo`, and an empty passwd would hide the Room Controller user.

It stays on the root's own filesystem; on btrfs that is the root's own subvolume, exactly what a release contains. A directory on another filesystem or subvolume (`/boot`, the ESP, `@log`, `@home`, `/mnt`, `/media`, a USB stick) is neither judged nor walked; `other_filesystems` in the JSON lists it, and `smartroom-integrity` shows it as information. A tech's uid-1000 USB stick never makes a room unsafe.

Exit codes: `0` the root passes, `1` it fails (unsafe), `3` the check itself could not run (a missing path, a bad stream, a crash). `3` is never a verdict on the root. The build side (`build-release`, `desk-check`, `check-image`, `release-pack`) refuses on any non-zero exit. A room never refuses a trial on `3`: `health-run` and the Mini's `smartroom-boot-commit` log it, show it on ops (`status --json` `release.root_check`, integrity reason `root-check-error`) and treat it as not proven unsafe, because a tool bug must never strand a room. `stage` refuses on it (reason `root-check-error`), since nothing is armed yet.

The exceptions are in the code with their reasons (`ROOT_EXEMPT_TREES`): what is below `/home`, `/opt/smartroom` itself and below (the Room Controller's own directory), what is below `/tmp` and `/var/tmp`, and systemd DynamicUser ids under `/var/lib/private` and the like. `/proc`, `/sys`, `/dev`, `/run` and `.snapshots` are not walked. They were derived from the good root `2026.11.21-studio-ws14b` (86,739 paths, ok), the Mini image `2026.11.21-mini` (98,635 paths, ok) and a repaired test Mac Studio (87,632 paths, ok); `2026.11.24-studio-edge-b` fails with 207 problems.

Every place a root comes from runs it, and a root that fails is refused:

- `build-release`: before it sends or signs (reason code `unsafe-root`);
- `stage`/`update`: on the received root, before anything is armed (`last_result` `refused`, `unsafe-root`);
- `health-run`: on a running update trial, at the start and again before mark-good. An update trial that fails is rolled back at once (no wait): reason `unsafe-root`, with the first paths in `last_result.findings`, for ops. The journal is flushed to disk before the rollback reboot, so the failed boot's log survives. A rollback or restore trial is not checked on the room. Build and signing still refuse an unsafe root.

Any refusal of `stage`/`update` after it has moved the previous release's boot files off the ESP puts them back, so the room keeps its one fallback.

`check-kept [--json] [--max-age S]` runs the invariant on every kept root this room could roll back or restore to (not the running root, which integrity checks). The result is cached in `/var/lib/smartroom/release-kept-roots.json` and shown, as information, in `status --json` (`keptRootsCheck`, and `rootCheck` on each release row); `status` never walks a root. `smartroom-integrity`'s live check runs it at most every six hours. Rollback and restore do not refuse on it. When another `smartroom-release` holds the btrfs top level (an update receiving its root), `check-kept` does not wait: it prints `busy: true` with `ok: null`, caches nothing, and the next run checks.

Every command that uses the btrfs top level (`stage`, `rollback`, `restore`, prune, `discard`, `build-release`, `doctor`, `migrate-confirm`, `check-kept`) takes one exclusive lock first, a flock on `/run/smartroom-release/top.lock`. The holder mounts the top level at `/run/smartroom-release/top` and unmounts it when done, so no process unmounts it under another. A mount left by a killed holder is taken over and unmounted by the next one.

The firmware's `check-image`, the installer's `desk-check`, `smartroom-integrity` and `smartroom-release-sign` call this same command; the firmware's `overlay/usr/bin/smartroom-release` is a byte copy of this file.

## Room screens

A trial requires the room pages when the box is adopted and has saved display settings. A room page is a kiosk Chromium main process of the Room Controller user whose URL names a room role (`?role=presentationDisplay`). A real room requires a page when a DRM display is connected. A test unit (`/etc/smartroom/test-room` names this machine) requires a page even with no DRM connector, because its screens are Hyprland headless outputs. A box that is not adopted, or adopted with no saved display settings, does not require pages. There is no switch. An old `require_room_pages` line in `release.conf` is ignored.

After the quiet window, and only then, health asks the Room Controller (`POST http://127.0.0.1:8790/local/display-self-test`, port from `room-controller.json` `localControlPort`) to power the configured projector and TVs, check each is connected, showing a non-black picture and reporting itself on, then restore the power and blank it found. The same request runs once just before `update` and `rollback`, and that result is the baseline (`/var/lib/smartroom/display-baseline.json`, also on the trial record). A display that already failed in the baseline does not fail this release. A display that fails and was fine, or absent, in the baseline fails the trial (`display-self-test`). A Room Controller with no such route is `skipped: unavailable` and does not fail the trial. A skipped baseline does not excuse a later failure.

## Rollback ownership

A rollback or restore is not checked for ownership on the room. `build-release` still refuses to send or sign an unsafe root, and `stage` still refuses one before anything is armed. Update trials still roll back on `unsafe-root`. An old `refuse_unsafe_rollback` line in `release.conf` is ignored. `check-kept` still reports kept roots as information. A rollback or restore that fails after moving the previous release's boot files off the ESP puts them back, as `stage` does. Older state files may still carry a `root_check` with `refused: false`; integrity shows that historical record and does not treat it as a reason.

## Commands

```
smartroom-release status [--json]       what runs, what is configured, the trial, the last result
smartroom-release channel status [--json]
smartroom-release channel dev --mark-home [--json]
smartroom-release channel production [--json]
smartroom-release channel return ID --reboot [--json]
smartroom-release rollout verify ORDER [--json]        a production rollout order and its ORDER.sig
smartroom-release rollout check ORDER [--room ID] [--at TIME] [--json]   should this room take it now
smartroom-release list [--json]
smartroom-release update RELEASE [--reboot] [--unsigned]   stage + arm   (RELEASE: directory or https URL)
smartroom-release stage RELEASE         write the release beside the running one; arm nothing
smartroom-release arm [--reboot]        arm the staged release
smartroom-release rollback [--reboot]   trial of the previous release
smartroom-release discard               drop a staged or armed (not yet booted) trial
smartroom-release restore N --no-reboot --json   the Room Controller's call (see below)
smartroom-release health-run            the boot service (not run by hand)
smartroom-release check-root [ROOT] [--json]   the root invariant (exit 1 unsafe, 3 the check could not run)
smartroom-release check-kept [--json] [--max-age S]   the invariant on the kept rollback roots (information)
smartroom-release build-release ...     make a release (see above)
smartroom-release become-room --dry-run | --yes [--json]   a backup server becomes a room (see below)
```

## Server role

A machine with `/etc/smartroom/server-role` runs the SmartRoom server, not a room (any file, link or directory at that path counts; it is never derived from the host name). There `update`, `stage`, `arm`, `rollback`, `restore`, `migrate` and `channel dev|production|return` refuse before they change anything: exit status 4, error code `server-role`. `--allow-server-role` lets one of them go on, by hand; the Room Controller's sudoers rules match whole command lines and never allow it. Reading, `discard`, `health-run`, `check-root`, `check-kept`, `build-release`, `esp-migrate` and `confirm-migration` still run. `status --json` has `serverRole`. The mark is in `release-carry.list`, so an update forced by hand keeps it.

`become-room --yes` (root) makes a backup server a room: it stops and disables every active or enabled `smartroom-server*.service` and `smartroom-runner-*.service`, drops `profile server` from `/etc/smartroom/extras.d/*.conf`, checks nothing of the server is still on, and only then removes the mark. `--dry-run` prints the steps and changes nothing; without either flag it refuses (`not-confirmed`). It refuses while a trial is pending (`trial-pending`) or when the mark is a directory (`unsafe`), fails `not-clean` if anything is left, and deletes no server data. The firmware's `docs/server-role.md` says how a server gets the mark.

## What it writes

Nothing the room boots from today is touched until the trial has passed.

- `@r-<id>`: the new root, a writable snapshot of the received stream. The room's
  own identity (`release-carry.list`: machine-id, hostname, ssh host keys, network
  profiles, the Room Controller's config and state, the first-boot latch) is copied
  into it, and its fstab and `/etc/default/limine` are pointed at it.
- `m1n1/boot-trial.bin`, `EFI/Linux/omarchy_linux-aurora-trial.efi`: the new boot set,
  beside the configured `m1n1/boot.bin` and `omarchy_linux-aurora.efi`. Each is
  copied beside its name, read back against the manifest's sha256, then renamed.
- A second Limine entry, `SmartRoom Release Trial`, in `limine.conf`. The configured
  entry is not edited.
- `smartroom-release/state.json` on the ESP: the state machine and its event log.

## Arming a trial

Order matters, and the last step is the one that makes it live:

1. Limine's one-shot (`LoaderEntryOneShot`) names the trial entry. U-Boot keeps its
   variables in RAM, so `efi-vars-save` writes them to `ubootefi.var`; the tool reads
   that file back and arms nothing if the one-shot is not in it.
2. `aura-try` is written last: `armed\n<m1n1/boot-trial.bin>\n`. On the next boot aura
   stage 1 rewrites it to `spent`, reads it back, arms a 178 s hardware watchdog, sets
   `chosen/aurora,trial` in the device tree, and runs the trial stage 2. If that image
   cannot start, aura boots the configured image after 10 s. `spent` can never run twice.

The trial command line carries `panic=10` (the tool refuses a release without it), the
trial root, `smartroom.release=<id>` and `watchdog.handle_boot_enabled=0`, so the kernel
does not feed a running watchdog and the health service must.

## The health check

`smartroom-release-health.service` runs on every boot and exits at once unless this boot
is a trial. On a trial boot it opens `/dev/watchdog` and feeds it, then samples every
5 s. A sample is healthy when the Room Controller has an established connection to its
server, the default route is up, at least as many displays are connected as before
the update, and (when this room's pages are required) a room page is running. The trial
passes after 5 quiet minutes of healthy samples that end within 15 minutes of the start,
and then the display self-test above. (`/etc/smartroom/release.conf`: `quiet_seconds`,
`limit_seconds`, `sample_seconds`, `min_displays`, `watchdog_device`, `keyring`,
`reboot_hook`).

On a pass it marks the release good in five resumable steps (`promoting` in the state):
keep the configured set as the previous one, point the configured Limine entry at the new
UKI and root (the one atomic switch), copy `boot.bin`, copy the UKI under its standard
name, point Limine at the standard name. A power cut at any step leaves an entry whose
UKI and root belong together; the next boot finishes the job.

On a miss it stops feeding the watchdog, removes the trial files and the marker, records
why, and reboots (hard reset if that fails). Every failure is a reboot: kernel panics
(`panic=10`), hangs (the hardware watchdog), a trial image that cannot start (aura), and
an unhealthy room (this service). The configured files were never changed, so the room
boots the previous release.

Reasons recorded: `health-timeout`, `lost-before-userspace` (the room came back on the
configured set before the service ever ran), `lost-after-userspace`, `trial-did-not-start`
(Limine ran the trial entry but aura did not run the trial image), `trial-incomplete` (aura
ran the trial image but Limine picked the configured entry), `unsafe-root` (the trial root
fails the root invariant; checked before the health wait and again before mark-good).

## Room Controller contract

`status --json` has the shape of the old snapshot helper (`available`, `running`, `fallback`,
`trial`, `firmware`, `count`, `protected`, `esp`) plus a `release` block (running,
configured, previous, boot, last_result), `serverRole`, and the last 20 events. `restore N --no-reboot
--json` arms a trial of the previous release and prints `{"accepted", "trialId",
"fallbackSnapshot", "rebootAt"}`; errors are `{"error": {"code", "message"}}`. The Room
Controller reboots the room itself after `restore`.

## Known gaps

- A Limine EFI update cannot be trialled: `BOOTAA64.EFI` is a fixed path in U-Boot.
  It is updated by a normal, careful install.
- After mark-good, the new release is the configured one. If it later fails to boot
  with no trial armed, `panic=10` reboots but there is no automatic return to the
  previous release; use `rollback` (or the macOS side of the Studio) until a boot
  counter is added.
- Releases are full streams. Incremental streams (`parent`) are in the manifest
  but not used yet.
- The ESP holds only the configured boot set and one fallback (previous, or
  trial while a trial is staged); older kept releases' boot files live on btrfs
  at `/var/lib/smartroom/boot-store/<id>/` with sha256 verification.
- A bad boot image plus a bad kernel image in the same trial is untested: the
  unconsumed Limine one-shot could send the fallback boot into the trial entry without
  the trial watchdog. Release builds check both files, so this needs two faults at once.
- On a Studio whose startup volume is macOS (a test Mac Studio), a trial that dies
  before Linux starts resets into macOS, not into Linux. The room's own release is
  untouched; blessing SmartRoom Firmware once more returns it, and the tool then records
  the failure. A room whose startup volume is SmartRoom Firmware has not been tried on
  hardware, because the safety rules for the test Studio keep macOS as the default.

## Hardware results (a test Mac Studio, test settings: 60 s quiet, 240 s limit)

- Healthy update: trial boots with `aurora,trial` set, the one-shot is consumed and the
  deletion persists, the release becomes configured, the previous set is kept.
- `rollback`: a trial of the previous release, becomes configured again.
- Room not healthy: `health-timeout`, clean reboot back onto the configured release.
- Kernel and initrd that cannot start, and a garbage kernel image: reset, then
  `lost-before-userspace`, files and trial entry cleaned up.
- Garbage boot image: aura falls back, then `trial-did-not-start`, cleaned up.

## Tests

`test/all` runs the whole path on a directory tree with a fake `btrfs`, a fake clock and
a real gpg key. `test/test_root_invariant.py` holds the invariant's cases (fake roots with
planted owners, synthetic btrfs send streams, real owners in a user namespace) and the
refusals of build-release, stage and the trial on both lines. `test/test_migrate_controller.py`
covers Room Controller migration, mirrored drop-ins, and live systemd transitions. The hardware
cycle on a Studio is described in the firmware repo (`docs/update-rollback.md`).
