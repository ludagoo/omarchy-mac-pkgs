# SmartRoom carry on omarchy-mac-pkgs

Rooms build from `smartroom/edge`. The Room Controller on an installed room
is `/opt/smartroom/room-controller` (`smartroom-controller.service`).
`smartroom-release` moves a package that already has the new name off the
previous paths on the trial root and again at boot. `smartroom/main` is not
the line rooms build from.

`smartroom/edge` (this branch) is our only active SmartRoom line on this fork:
upstream omacom `main` (`95b0dd9`, synced 2026-11-20) plus the SmartRoom
carry below, the edge boot packages, and `smartroom-release`. The older
`smartroom/main` branch is retired.

`omarchy-apple-silicon-boot-check` already accepts `aura` as the bootloader
for `linux-aurora` (it refuses a root that has both `aura` and
`m1n1-aurora`). No change to that check was required. The edge image installs
`aura` from `smartroom/pkgbuilds/aura` (ludagoo/aura `ave/t6021-fw`: aura
main plus the hand-off of both t6021 encoders' firmware) and `linux-aurora`
7.3 from `smartroom/pkgbuilds/linux-aurora` (ludagoo/linux
`smartroom/edge-kernel-3`: the Aurora encoder stack of `ave/t6021-j475c` on
aurora-silicon `integration/aurora`, J475c auxiliary DMA blocks left
disabled, plus the J475c SMC sensor tree from `smc/j475c-sensors`, the
apple-ave sysfs usage counter from `ave/usage-counter`, and the J475c
`dcpext2`/`dcpext3` three-display device-tree wiring (`7.3.0.aurora0sredge4-1`,
commit `7149d1ac27bf522f1996e9bac69d9daaac04b5ae`)). Each commit is named once,
as `_commit` at the top of its PKGBUILD; the aura qualification record gets it
from there. Both are signed into the SmartRoom repo in place of the channel
packages. See [smartroom/docs/carried-packages.md](smartroom/docs/carried-packages.md)
for the maintained build, re-sync, upstream PR tracking, and release-pinning
process for every carried package.
The kernel is not the omarchy-pkgs#3025 pin `4454eda`: cherry-picking the
encoder commits onto that tip conflicted in the ave driver, so the package
builds the ludagoo tree, which has those commits and, in its base, the
AQC113 own-address filter, and does not have the pin's M3/Neo carry.

The 7.3 kernel's GPU driver is named `aurora`. The published edge
`mesa-aurora` (20261107, `b7b03c5b3b8`) opens only `asahi`, so EGL fails and
Hyprland aborts at start, with or without a screen. `smartroom/pkgbuilds/mesa-aurora`
is the omarchy-pkgs#3025 (edgeB2) recipe, unchanged: omacom/mesa
`carry/edgeB-7.3` `23791c134af`, which opens `aurora` and still accepts
`asahi`. It builds `mesa-aurora` and `vulkan-aurora`, and the image takes
both from the SmartRoom repo by name. Drop it when the edge channel
publishes that Mesa or a newer one.

### What an edge room runs that only we maintain

Each row is a full build of ours that the edge image installs from the signed
SmartRoom repo instead of the channel's package. The recipe is in this repo,
so every one can be rebuilt; the commit each builds is `_commit` in its
PKGBUILD.

| Package | Source we build | Why not the channel's | Drop when |
| --- | --- | --- | --- |
| `linux-aurora` 7.3 | ludagoo/linux `smartroom/edge-kernel-3` `7149d1ac` (`smartroom/pkgbuilds/linux-aurora`) | The edge channel is still 7.2.11; the t6021 encoder stack, the J475c SMC sensor tree, the apple-ave usage counter, and the J475c `dcpext2`/`dcpext3` three-display wiring are not upstream | Omarchy's edge channel publishes 7.3 (edgeB2) with the encoder stack, and our sensor, counter, and display patches are upstream or dropped |
| `aura` | ludagoo/aura `13fb8688` (`smartroom/pkgbuilds/aura`) | The channel ships m1n1-aurora, not aura, and not the t6021 encoder firmware hand-off | Omarchy publishes aura as the Mac boot loader with the t6021 hand-off |
| `mesa-aurora`, `vulkan-aurora` | omacom/mesa `carry/edgeB-7.3` `23791c134af` (`smartroom/pkgbuilds/mesa-aurora`, the omarchy-pkgs#3025 recipe unchanged) | The published edge Mesa opens only `asahi`; the 7.3 kernel's GPU is `aurora`, so Hyprland cannot start | The edge channel publishes that Mesa or a newer one |
| `chromium-smartroom` 158 | Arch Linux ARM's chromium PKGBUILD plus `sr-0001`..`sr-0016` (`smartroom/pkgbuilds/chromium-smartroom`; `BUILT` names the package the image pins) | Omarchy's Chromium has no direct V4L2 decode and encode for AVD and AVE | Omarchy's Chromium carries V4L2 decode and encode for AVD/AVE (the `sr-0001`..`sr-0007` changes are prepared for Chromium main) |
| `v4l2loopback-aurora` | Upstream v4l2loopback `v0.15.4` against our `linux-aurora-headers` (`smartroom/pkgbuilds/v4l2loopback-aurora`) | A prebuilt module for exactly our kernel (the room's network camera, `/dev/video30`); the channel has none for it | Never as a patch; rebuilt with every `linux-aurora` build |

`chromium-smartroom` is a long compile (hours on a Studio), so the installer's
`smartroom/build-packages` copies the built file (`room/prebuilt.sha256`)
instead of building it. `smartroom/test/chromium-smartroom-recipe-test.sh`
fails when the recipe here is not the one that built that file
(`.BUILDINFO`'s `pkgbuild_sha256sum`), unless `BUILT` names the change as
`recipe_after_build` (a recipe change waiting for its build).

The recipe declares the shared libraries the package links (`_soname_depends`,
2026-11-24). They are not a hand list: `soname-depends PACKAGE` reads the built
package's ELF NEEDED entries and keeps each soname a repository package provides
(`NEEDED` holds that record for the shipped build; the recipe test checks the
PKGBUILD list against it). makepkg turns `libsimdutf.so` into the version the
build linked (`libsimdutf.so=36-64`), so pacman, and the image build with it,
refuse a package set whose provider ships another soname. That is how
`2026.11.24-studio-edge-c` shipped a Chromium that could not start (simdutf
9.3.0 ships `.so.37`). After each build: run `soname-depends` on the new package,
write `NEEDED`, update `_soname_depends` if it changed, and drop
`recipe_after_build` from `BUILT`. The shipped `158.0.8127.36-3` predates this;
pkgrel 4 is the first build that declares them.

How each of these reaches a room: the installer's `smartroom/build-packages`
builds it from the `_commit` here (or `copy-prebuilt` copies the pinned
`chromium-smartroom` file), signed with the SmartRoom package key, into the
SmartRoom repo. A release build (`smartroom/build-image` without `--dev`)
records it, with its version and sha256, in that release's `PACKAGES` and
serves it from the release's signed `[smartroom-release]` repository. A room
takes a new build only when it switches to the release that contains it
(`smartroom-release-repo switch`); nothing pulls it from a live repository.

`smartroom-release` (recipe `smartroom/pkgbuilds/smartroom-release`) is the Studio and Mini update
and rollback tool built on aura's trial boot (`aura-try`); see `docs/smartroom-release.md` in
ludagoo/smartroomcontrollerfirmware, installed as its README. Its source and unit tests live
canonically in that repository (`overlay/`, `test/smartroom-release/`); this fork carries only the
recipe, which builds the package from a pinned firmware commit, and
`smartroom/test/smartroom-release-recipe-test.sh`, which checks that recipe and that no copy of the
tree is back here. It installs a
release's root and boot set beside the running one, boots it once under aura's 178 s
hardware watchdog, and keeps it only when the room proves healthy (Room Controller
connected, network up, no screen lost, five quiet minutes inside fifteen); otherwise aura
boots the previous set by itself.
The firmware's `test/smartroom-release/all` runs the whole path offline with a fake `btrfs` and a fake clock.
It also holds the root invariant, `smartroom-release check-root` (2026-11-24): the one rule for every root a room can boot (no system path a login id or the Room Controller user owns, root-owned system dirs and sudoers, `visudo -c`). `build-release` refuses to send or sign a root that fails it, `stage` refuses to arm one, and the trial's `health-run` rolls back a trial that fails it (`unsafe-root`). The firmware's image checks and integrity report and the installer's `desk-check` call this command; the package installs the firmware's `overlay/usr/bin/smartroom-release` unchanged, so the image and the package carry one file. `build-release --source-path` makes the Studio release from a built image (installer `smartroom/release-pack`).

#### smartroom-release: the process

- **What we carry and why.** One package recipe of ours, no upstream file touched. Nothing in
  Omarchy or Asahi trials a boot set under aura; this is how a Studio gets updates and an
  automatic rollback with no person. It rides only on `smartroom/edge`, because `aura`
  (the enrolled first stage and its `aura-try` marker) exists only on the edge line.
- **How to rebuild it reproducibly.** It is a Python script plus data files, `arch=any`, built
  from ludagoo/smartroomcontrollerfirmware at one commit by ludagoo/omarchy-mac-installer
  `smartroom/build-packages` (`smartroom-release` is in its package list), which sets
  `SMARTROOM_FIRMWARE_COMMIT` (`_commit`), `SMARTROOM_FIRMWARE_DATE` (`pkgver`, the commit date)
  and optionally `SMARTROOM_FIRMWARE_REPO` (default the GitHub repository). `prepare()` refuses a
  checkout at another commit; `check()` runs the firmware's `test/smartroom-release/all` (needs
  `python3`, `tar`, `zstd`, `gpg`, `visudo`). Change the tool, its tests or its README in the
  firmware, then move the pin; change only the recipe here.
- **How to re-sync.** There is no upstream. Three things outside it can move and are the
  reason to re-test: aura's `trial.rs` (marker format `armed\n<path>\n`, the `chosen/aurora,trial`
  property, the 10 s fall-back), omarchy-mac-boot's Limine entry layout (`limine.conf`'s kernel entry
  and its `LoaderEntryOneShot` behaviour through U-Boot's `ubootefi.var`), and the Room Controller's
  snapshot-helper contract (`fw/docs/room-snapshots-contract.md`). After bumping `aura` or
  `omarchy-mac-boot`, run the firmware's `test/smartroom-release/all` and one hardware cycle
  (`fw/docs/update-rollback.md`: a good release, an unhealthy one, a bad UKI).
- **How it gets into a pinned release.** A release pins exact package versions:
  the image build records this package's file name and sha256 in the image's package list like
  any other SmartRoom package; `desk-check` asserts the binary, the health unit, the release
  keyring and the Room Controller pin. Releases themselves are signed with the SmartRoom
  package key (the public key is `/usr/share/smartroom/release-keyring.gpg`).
- **Disk drift and as-installed snapshots.** On stage: create a nested `.snapshots` under the new root and
  `pacman-key --add` + `--lsign-key` the release keyring into that root's gnupg so
  pacman stops asking to import it; precompile shipped SmartRoom Python
  (`compileall`) so runtime writes no `__pycache__`. On promote: finalize
  limine defaults, re-import the key, run `smartroom-integrity record`, then
  take a read-only snapper snapshot `release <id> as installed` as type=post
  paired with a throwaway pre (snapper rejects orphan posts; no cleanup
  algorithm; `EXCLUDE_SNAPSHOT_TYPES=post` skips the post UKI;
  `limine-snapper-remove` clears the pre's UKI). Also rewrite
  `ROOT_SUBVOLUME_PATH` / `ROOT_SNAPSHOTS_PATH` to the live `@r-<id>` so
  limine-snapper-sync keeps working after the first promote. Firmware side:
  `smartroomcontrollerfirmware` `docs/disk-drift.md`.
- **Outgoing drift archive and home snapshots.** On stage: if the outgoing root has
  drift, `smartroom-integrity archive-outgoing` writes
  `/var/lib/smartroom/drift-archive/<old>-<time>/` (last 5; never blocks;
  never re-applies). Pending unacknowledged hand changes in
  `/var/lib/smartroom/integrity/hand-changes-pending.json` hold an update
  (`hand-changes`, failing closed on corrupt JSON). On promote: also take a
  home as-installed snapper snapshot (`-c home`, nested `/home/.snapshots` on
  `@home` so it survives root replace). Home runtime IGNORE list and layout
  extras: see `docs/disk-drift.md`.
- **ESP budget.** The ESP holds only the configured boot set and one
  fallback (previous, or trial while a trial is staged). Kept-release UKI and
  stage2 copies live on btrfs at `/var/lib/smartroom/boot-store/<id>/` with
  sha256 in `meta.json`; `rollback` / `restore` / `smartroom-rollback to`
  copy them back to the ESP trial slots. Stage computes the worst-case bytes
  promote will need, offloads the legacy ESP `smartroom-release/uki` store
  first, and refuses with `esp-full` in status JSON when it still does not
  fit. Promote failure is recovered to a bootable release (`promote-failed`).
  `smartroom-release esp-migrate` cleans rooms that still have the old ESP
  store or legacy `esp-hold` park files.

`user4k.patch` in the omarchy-mac-boot recipe is the upstream console change,
its cases after upstream's M4 cases, and one more that checks user4k leaves
`panic=10` on the default command line.
The Limine boot test reports an Asahi kernel for the one console-leaf call
that has no boot-update environment; Aurora's user4k cases stay in the
console test. `smartroom/pkgbuilds/omarchy-mac-boot/recipe-test.sh` applies
the patch as the recipe does and runs the patched console test.

`omarchy-apple-silicon-boot-check` still requires a blake2 hash on a Limine
entry. It skips that compare only when the last `ENABLE_VERIFICATION` is
`no` (packaged conf, then drop-ins, then `/etc/default/limine`) and the path
is exactly `boot():/EFI/Linux/omarchy_<kernel>.efi`. SmartRoom's drop-in is
what sets `no`. The UKI must still exist and carry the installed kernel, and
a hash that is present is still compared. An entry with no hash and no `no`
still fails.

Rooms run no desktop, so the only changes to Omarchy's boot logic are what a
headless room needs; everything else is kept unchanged from upstream `main`
(mirrored here as `main`, fast-forward only).

## Base

| | |
| --- | --- |
| Base commit | `95b0dd9776c7e24e687b62665d152e885a453777` (omacom/omarchy-mac-pkgs main, "Merge pull request #164 … docs/manual-hardware-truth") |
| Last sync | 2026-11-20 (from `63a6941`, 23 commits: the M4 display switches in `setup/grub-console.sh`, `update-verify`'s owner-managed boot chains, the Limine sync skip after a snapper cleanup, the integration fixtures). Sync at least once a month and whenever omacom touches a file this carry patches. |
| Stable channel today | `omarchy-mac-boot 20261104-1` = omarchy-mac-pkgs `7e50e937` + `user4k.patch` (omacom/omarchy-pkgs recipe). Our base is newer than that pin: it also has the changes listed under "Last sync". `user4k.patch` (omacom/omarchy-mac-pkgs#46, still open) is carried onto our base: the same `grub-console.sh` change, its test cases after upstream's M4 cases. |

## Carried patches

| # | What | Why | Upstream PR candidate? | Drop when |
| --- | --- | --- | --- | --- |
| 1 | `CARRY.md`, `smartroom/sync-upstream.sh`, `smartroom/upstream-drafts/` | This file, the sync script, and the PR texts for #2 and #3 (drafts; the maintainer sends them to omacom) | No (ours) | Never |
| 2 | `omarchy-mac-boot/setup/limine-boot.sh`: keep a `TARGET_OS_NAME` the image (or an admin) already set in `/etc/default/limine`, default `Omarchy`; key the menu entry by that name. `test/apple-limine-boot-test.sh`, `test/apple-grub-console-test.sh`, `test/mac-limine-cmdline-test.sh`: the image's checksum drop-in and `panic=10` survive that first-boot rewrite | The Limine entry must say "SmartRoom Firmware"; without this, first boot's setup-boot rewrites it to "Omarchy". The same rewrite keeps only `TARGET_OS_NAME`, so `ENABLE_VERIFICATION=no` has to live in a drop-in the leaf does not touch (`/etc/limine-entry-tool.d/`, loaded after `/etc/limine-entry-tool.conf`'s `yes` and before `/etc/default/limine`). `panic=10` is a word of `GRUB_CMDLINE_LINUX_DEFAULT`: the console leaf does not rewrite that line, and `omarchy-mac-limine-cmdline` copies it onto the UKI line. The leaf's own test runs both scripts on that built configuration and checks the drop-in still wins (the menu gets no checksum; without the drop-in the packaged `yes` puts one on) and that `panic=10` is on the derived UKI line | Yes: "let an image name its Limine entry" | omacom takes it, or adds another way to name the entry |
| 3 | `omarchy-mac-boot/.../omarchy-mac-first-boot`: a headless image (`/etc/omarchy-mac-boot/headless`) stages no owner provisioning, enables no display manager and never takes tty1 on a failure (the unit fails; the next boot retries) | Rooms have no person and no display; stock first boot hard-fails without the runtime's owner provisioning and otherwise waits on tty1 forever | Yes: "first boot for headless images" | omacom takes it |
| 4 | `smartroom-omarchy-helpers/`: a tiny package of the omacom/omarchy runtime files the boot package, the image builder and first boot read, **copied unchanged** (tag in `SOURCE`, list in `FILES`, `sync-from-runtime` to refresh) | Lets `omarchy-mac-boot` drop its `omarchy` dependency (the full desktop) without reimplementing anything. One omarchy-settings file is deliberately left out: the mkinitcpio HOOKS baseline `00-omarchy-hooks.conf`, which names `plymouth` on a Mac; without it mkinitcpio's default plus omarchy-mac-boot's 90-95 drop-ins give Omarchy's exact hook list minus `plymouth` (checked on the stock image) | No (ours) | omacom splits these helpers out of `omarchy` themselves |
| 5 | `smartroom/pkgbuilds/`: the omacom/omarchy-pkgs recipe for `omarchy-mac-boot`, unchanged except source (this fork), `depends` (`smartroom-omarchy-helpers` + `sudo` instead of `omarchy`; `asahi-scripts` as the stable 20261104-1 has it) and pkgver/_commit from the build; and the helpers' recipe | omacom builds its packages in omarchy-pkgs from omacom main; ours build from this fork | No (ours) | Never |
| 6 | `smartroom-boot-os/` and its recipe: `smartroom-boot-os macos\|firmware [--once] [--reboot]`, supporting Apple Silicon (`aurora-bless`) and Intel T2 `Macmini8,1` (`efibootmgr` + `efivarfs`) | Zoom-room Macs switch between SmartRoom Firmware and macOS (Zoom Rooms) from Linux with no macOS password. Apple Silicon uses `aurora-bless` (`boot-volume` / `alt-boot-volume`); Intel T2 uses `efibootmgr` (`BootOrder` / `BootNext`), creates a missing SmartRoom entry, reconstructs a missing macOS `Boot####` entry from `/boot/smartroomos/macos-boot-device.bin` when `bless` overwrote `Boot0080`, and syncs Apple `efi-boot-device*` / `efi-boot-next*` efivars when present | No (ours) | Never |
| 7 | `omarchy-mac-boot/setup/grub-console.sh`: on a headless (`/etc/omarchy-mac-boot/headless`), unencrypted image the root-device wait is `x-systemd.device-timeout=60`, not `0` (an older endless value is replaced); an encrypted image or a Mac that is not headless keeps `0`. `test/headless-device-wait-test.sh` (a new file, so `user4k.patch`'s hunks in the existing grub-console test still apply) | A room with a missing or unreadable root disk waited for ever in the initramfs with no screen; after 60 s systemd reaches the emergency target, which the room's initrd hook turns into a reboot | Maybe: "finite root wait for images with nobody to unlock" | omacom takes it |
| 8 | `smartroom/pkgbuilds/smartroom-release` (source and tests canonical in ludagoo/smartroomcontrollerfirmware): trial-boot update and automatic rollback for Studio (aura-try) and Intel Mini (Limine one-shot + iTCO/softdog), root ownership invariant, pre-rename Room Controller migration (`controller_legacy.py`), and remote migrate for old Minis | Parity: one update tool on both lines; old Minis move without a USB visit. See the process above | No (ours) | Never |
| 9 | Fork workflows & lints: `.github/workflows/` (all `workflow_dispatch`-only, adding `check.yml` and `smartroom-ci.yml`), `bin/test-ci.sh`, `test/workflows.sh`, `legacy-aliases.txt` (read by `smartroom/test/legacy_names_lint.py`), `ai-attribution-allow.txt`, and SmartRoom headers in `README.md` and `AGENTS.md` | Keep fork CI manual/secret-free and guard SmartRoom naming, attribution, and workflow policy | No (ours) | Never |

Nothing else differs from omacom (#6, #7, #8, and #9 are our additions beside theirs). In particular the initramfs, in-place
encryption (still switchable: `omarchy/install.conf` on the ESP, `encrypt=1`),
vendor firmware, Limine activation, snapshots and factory reset are
upstream's code.

### Why patch the boot package instead of installing `omarchy` and turning things off

Final model (2026-11-17): rooms never run `omarchy-update`; they take
our own fixed releases. So "an Omarchy update re-enables sddm" is not a risk,
and the deciding question is what keeps this fork easy to sync. Dropping one
dependency and adding a package of unchanged copies touches no upstream file
but the recipe; installing `omarchy` would put the whole desktop (hyprland
session, quickshell, uwsm, sddm, plymouth, owner provisioning, its
`omarchy-apply-system` defaults) on every room, and each would need its own
"turn it off" patch, all of which move with every Omarchy release.

## Branches

- `main`: an exact mirror of omacom's `main`. Fast-forward only, never commit to it.
- `smartroom/edge`: `main` + the carry above. Syncs with upstream by a reviewed `--no-ff` merge (never rebased or force-pushed).

## Syncing with upstream

```sh
smartroom/sync-upstream.sh          # fast-forward main, show how far behind smartroom/edge is
smartroom/sync-upstream.sh --merge  # merge upstream main into a local sync/upstream-<date> branch from smartroom/edge
```

After a sync: check that `smartroom/pkgbuilds/omarchy-mac-boot/user4k.patch`
still applies (`patch -d omarchy-mac-boot --dry-run -Np2 <…/user4k.patch`)
and run the console test on the patched copy, update "Base commit" and "Last
sync" above, run `bin/test-ci.sh` (in an Arch Linux environment) and
`OMARCHY_TEST_RUNTIME=<omarchy checkout at the tag in smartroom-omarchy-helpers/SOURCE> smartroom-omarchy-helpers/test/all`;
when omacom/omarchy-pkgs moves its `omarchy-mac-boot` recipe, diff it against
`smartroom/pkgbuilds/omarchy-mac-boot/PKGBUILD`; when the channel moves
to a new Omarchy release, run `smartroom-omarchy-helpers/sync-from-runtime`.
Then rebuild with `ludagoo/omarchy-mac-installer` `smartroom/build-packages`.

Every workflow under `.github/workflows/` is `workflow_dispatch`-only (enforced
by `test/workflows.sh`), read-only, and uses no secrets. `.github/workflows/smartroom-ci.yml`
runs every package's `test/all` (including `smartroom-boot-os`), `test/workflows.sh`,
and `smartroom/test/all` in upstream `tests.yml`'s pinned Arch container, comparing
`smartroom-omarchy-helpers` against `omacom/omarchy` at its `SOURCE` commit.
`.github/workflows/check.yml` dispatches `bin/test-ci.sh`.

`omarchy-mac-first-boot` also populates the `smartroom` keyring when the
image ships `/usr/share/pacman/keyrings/smartroom.gpg`: a SmartRoom release
image (`ludagoo/omarchy-mac-installer`) takes every package
from one repository signed with the SmartRoom package key, and each Mac's
first boot makes its keyring from that directory. Stock images ship no such
file and populate what they did before (`mac-first-boot-test.sh`,
`keyring-smartroom`).

## Rules

- Do not add AI-attribution, co-author, or assistant trailers, or AI tool
  credits, in code, docs, or commits (`smartroom/test/ai_attribution_lint.py`
  checks the tree).
- Upstream PRs go to the appropriate upstream repository (for example
  `omacom/omarchy-mac-pkgs` for Omarchy boot/package changes) after maintainer
  review.
