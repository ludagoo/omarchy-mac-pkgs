#!/usr/bin/env python3
"""Server role: /etc/smartroom/server-role refuses room-channel updates, and
become-room turns a backup server into a room. Offline, on the World of
test_release (a fake btrfs, a fake clock, no systemctl, no reboot)."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from test_release import World, sr

RELEASE_URL = "https://releases.example.org/releases/2026.11.28-studio-production"
# Every command that changes which root boots next or which key is trusted, as argv.
GUARDED = {
    "update": ["update", RELEASE_URL, "--reboot"],
    "stage": ["stage", "/nonexistent-release"],
    "arm": ["arm"],
    "rollback": ["rollback", "--reboot"],
    "restore": ["restore", "1", "--no-reboot"],
    "migrate": ["migrate", "/nonexistent-release"],
    "channel dev": ["channel", "dev", "--mark-home"],
    "channel production": ["channel", "production"],
    "channel return": ["channel", "return", "2026.11.28-studio-production", "--reboot"],
}
# Commands that read, clean up, finish a booted trial or build: never refused.
UNGUARDED = {"status", "list", "discard", "health-run", "build-release", "check-root", "check-kept",
             "migrate-check", "confirm-migration", "esp-migrate", "become-room", "rollout"}


def tree(root: Path) -> list:
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        for name in sorted(dirnames + filenames):
            path = Path(dirpath) / name
            st = path.lstat()
            out.append((str(path), st.st_size, st.st_mtime_ns, os.readlink(path) if path.is_symlink() else None))
    return sorted(out)


class ServerWorld(World):
    def mark(self, text="server\n"):
        path = self.prefix / "etc/smartroom/server-role"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def unit(self, name, enabled=True):
        system = self.prefix / "etc/systemd/system"
        (system / "multi-user.target.wants").mkdir(parents=True, exist_ok=True)
        (system / name).write_text("[Service]\nExecStart=/bin/true\n")
        if enabled:
            (system / "multi-user.target.wants" / name).symlink_to(f"../{name}")

    def enabled(self, name):
        return (self.prefix / "etc/systemd/system/multi-user.target.wants" / name).is_symlink()

    def error(self, out):
        return json.loads(out.strip().splitlines()[-1])["error"]


class Classification(unittest.TestCase):
    def test_every_command_is_guarded_or_known_safe(self):
        """A new command must be put on one side; none may slip past the guard unnoticed."""
        guarded = set(sr.SERVER_ROLE_GUARDED)
        self.assertEqual(set(sr.COMMANDS), guarded | UNGUARDED | {"channel"})
        self.assertFalse(guarded & UNGUARDED)
        self.assertEqual(set(sr.SERVER_ROLE_GUARDED_CHANNEL), {"dev", "production", "return"})
        self.assertEqual({k.split()[0] if k.startswith("channel") else k for k in GUARDED}, guarded | {"channel"})

    def test_only_guarded_commands_take_the_override(self):
        parser = sr.build_parser()
        for name, argv in GUARDED.items():
            args = parser.parse_args(argv + ["--allow-server-role"])
            self.assertTrue(args.allow_server_role, name)
        for argv in (["status"], ["list"], ["discard"], ["channel", "status"], ["become-room", "--yes"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parser.parse_args(argv + ["--allow-server-role"])

    def test_become_room_wants_one_of_dry_run_or_yes(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            sr.build_parser().parse_args(["become-room", "--dry-run", "--yes"])


class Guard(unittest.TestCase):
    def setUp(self):
        self.w = ServerWorld(self)

    def test_no_mark_is_a_room(self):
        self.assertFalse(sr.is_server_role(self.w.host))
        code, out, _ = self.w.run("status", "--json")
        self.assertEqual(code, 0)
        self.assertIs(json.loads(out)["serverRole"], False)
        self.assertEqual(self.w.run("channel", "production")[0], 0)

    def test_every_room_channel_command_is_refused_and_changes_nothing(self):
        self.w.mark()
        before = tree(self.w.prefix)
        for name, argv in GUARDED.items():
            with self.subTest(name):
                code, out, err = self.w.run(*argv, "--json")
                self.assertEqual(code, sr.SERVER_ROLE_EXIT)
                self.assertEqual(code, 4)
                error = self.w.error(out)
                self.assertEqual(error["code"], "server-role")
                self.assertIn(name, error["message"])
                self.assertIn("/etc/smartroom/server-role", err)
                self.assertIn("--allow-server-role", err)
                self.assertIn("become-room", err)
        self.assertEqual(tree(self.w.prefix), before)
        self.assertEqual(self.w.host.reboots, 0)
        self.assertFalse((self.w.esp / "smartroom-release/state.json").exists())

    def test_the_refusal_comes_before_the_root_check(self):
        self.w.mark()
        with mock.patch.object(sr, "require_root", side_effect=AssertionError("ran past the guard")):
            code, _, _ = self.w.run("update", RELEASE_URL)
        self.assertEqual(code, 4)

    def test_any_kind_of_mark_counts(self):
        mark = self.w.prefix / "etc/smartroom/server-role"
        mark.parent.mkdir(parents=True, exist_ok=True)
        for make in (lambda: mark.write_text(""), lambda: mark.symlink_to("/nonexistent"), mark.mkdir):
            make()
            with self.subTest(kind=mark.is_symlink() and "link" or mark.is_dir() and "dir" or "file"):
                self.assertTrue(sr.is_server_role(self.w.host))
                self.assertEqual(self.w.run("channel", "production")[0], 4)
            if mark.is_dir() and not mark.is_symlink():
                mark.rmdir()
            else:
                mark.unlink()

    def test_the_mark_is_never_read_from_the_host_name(self):
        (self.w.prefix / "etc/hostname").write_text("smartroom-server\n")
        self.assertFalse(sr.is_server_role(self.w.host))
        self.assertEqual(self.w.run("channel", "production")[0], 0)

    def test_reading_cleaning_up_and_building_still_run(self):
        self.w.mark()
        for argv in (["status"], ["status", "--json"], ["list", "--json"], ["channel", "status", "--json"],
                     ["discard"]):
            with self.subTest(argv=argv):
                code, _, err = self.w.run(*argv)
                self.assertEqual(code, 0, err)
        code, out, _ = self.w.run("status", "--json")
        self.assertIs(json.loads(out)["serverRole"], True)
        _, out, _ = self.w.run("status")
        self.assertIn("role       server", out)

    def test_a_trial_armed_before_the_mark_still_finishes(self):
        self.assertEqual(self.w.run("update", str(self.w.release()), "--unsigned")[0], 0)
        self.w.mark()
        self.w.trial_boot()
        self.w.host.health_log = []
        code, _, err = self.w.run("health-run")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.w.state()["configured"]["release"], "2026.11.21-1")

    def test_the_override_goes_on_says_so_and_carries_the_mark(self):
        self.w.mark("server\n# by hand\n")
        code, _, err = self.w.run("stage", str(self.w.release()), "--unsigned", "--allow-server-role")
        self.assertEqual(code, 0, err)
        self.assertIn("--allow-server-role was given", err)
        state = self.w.state()
        self.assertEqual(state["trial"]["phase"], "staged")
        carried = self.w.prefix / "top" / state["trial"]["root"] / "etc/smartroom/server-role"
        self.assertEqual(carried.read_text(), "server\n# by hand\n")
        # Arming the staged trial is a room-channel change too.
        self.assertEqual(self.w.run("arm")[0], 4)
        self.assertEqual(self.w.run("arm", "--allow-server-role")[0], 0)

    def test_the_overridden_channel_move_runs(self):
        self.w.mark()
        code, out, _ = self.w.run("channel", "production", "--allow-server-role", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["channel"], "production")

    def test_the_carry_list_names_the_mark(self):
        self.assertIn("/etc/smartroom/server-role", sr.carry_entries(self.w.host))

    def test_rollout_check_refuses_to_apply_on_a_server(self):
        self.w.mark()
        order = {
            "schema": 1,
            "kind": sr.ROLLOUT_KIND,
            "channel": "production",
            "release": "2026.11.28-studio-production",
            "line": "studio",
            "stage": "canary",
            "canary": ["room-101"],
            "window": {"start": "2026-11-28T00:00:00Z", "end": "2026-11-29T00:00:00Z"},
            "soakHours": 12,
            "issued": "2026-11-28T00:00:00Z",
        }
        order_path = self.w.tmp / "order.json"
        order_path.write_text(json.dumps(order))
        (self.w.tmp / "order.json.sig").write_bytes(b"sig")
        with mock.patch.object(sr, "verify_rollout_signature", return_value="26436A50BDD17118770DE9185FDA1532DC448891"):
            code, out, _ = self.w.run("rollout", "check", str(order_path), "--room", "room-101",
                                      "--at", "2026-11-28T12:00:00Z", "--json")
        self.assertEqual(code, 0)
        doc = json.loads(out)
        self.assertIs(doc["apply"], False)
        self.assertEqual(doc["reason"], "server-role")
        self.assertIs(doc["serverRole"], True)


class BecomeRoom(unittest.TestCase):
    def setUp(self):
        self.w = ServerWorld(self)
        self.w.mark()
        self.w.unit("smartroom-server.service")
        self.w.unit("smartroom-server-production.service")
        self.w.unit("smartroom-runner-deploy-dev.service")
        self.w.unit("smartroom-runner-build.service", enabled=False)
        self.w.unit("smartroom-controller.service")
        self.extras = self.w.prefix / "etc/smartroom/extras.d"
        self.extras.mkdir(parents=True, exist_ok=True)
        (self.extras / "use.conf").write_text("# profiles\nprofile server\nprofile sidecam\n")
        (self.extras / "use.conf").chmod(0o640)
        (self.extras / "other.conf").write_text("server\nprofile = server\nqa-rig\n")
        (self.extras / "keep.conf").write_text("profile sidecam\n")

    def become(self, *flags):
        return self.w.run("become-room", *flags, "--json")

    def test_it_refuses_without_yes(self):
        before = tree(self.w.prefix)
        code, out, err = self.become()
        self.assertEqual(code, 1)
        self.assertEqual(self.w.error(out)["code"], "not-confirmed")
        self.assertIn("--yes", err)
        self.assertEqual(tree(self.w.prefix), before)

    def test_dry_run_lists_the_steps_and_changes_nothing(self):
        before = tree(self.w.prefix)
        code, out, _ = self.become("--dry-run")
        self.assertEqual(code, 0)
        doc = json.loads(out)
        self.assertTrue(doc["dryRun"])
        self.assertFalse(doc["changed"])
        self.assertEqual(doc["steps"], [
            "stop and disable smartroom-runner-deploy-dev.service",
            "stop and disable smartroom-server-production.service",
            "stop and disable smartroom-server.service",
            "drop the server profile from /etc/smartroom/extras.d/other.conf",
            "drop the server profile from /etc/smartroom/extras.d/use.conf",
            "remove /etc/smartroom/server-role",
        ])
        self.assertEqual(tree(self.w.prefix), before)
        _, text, _ = self.w.run("become-room", "--dry-run")
        self.assertIn("would remove /etc/smartroom/server-role", text)

    def test_yes_stops_the_server_drops_its_profile_and_removes_the_mark_last(self):
        order = []
        real_stop = self.w.host.stop_and_disable
        real_unlink = Path.unlink

        def stop(unit):
            order.append(unit)
            real_stop(unit)

        def unlink(path, *a, **kw):
            if path.name == "server-role":
                order.append("mark")
            return real_unlink(path, *a, **kw)

        with mock.patch.object(self.w.host, "stop_and_disable", stop), mock.patch.object(Path, "unlink", unlink):
            code, out, err = self.become("--yes")
        self.assertEqual(code, 0, err)
        doc = json.loads(out)
        self.assertTrue(doc["changed"] and doc["clean"])
        self.assertEqual(order[-1], "mark")
        self.assertEqual(len(order), 4)
        self.assertFalse(sr.is_server_role(self.w.host))
        for unit in ("smartroom-server.service", "smartroom-server-production.service",
                     "smartroom-runner-deploy-dev.service"):
            self.assertFalse(self.w.enabled(unit), unit)
        self.assertTrue(self.w.enabled("smartroom-controller.service"))
        self.assertEqual((self.extras / "use.conf").read_text(), "# profiles\nprofile sidecam\n")
        self.assertEqual((self.extras / "use.conf").stat().st_mode & 0o777, 0o640)
        self.assertEqual((self.extras / "other.conf").read_text(), "qa-rig\n")
        self.assertEqual((self.extras / "keep.conf").read_text(), "profile sidecam\n")
        # A room now: a second become-room has nothing to do, and room-channel updates run.
        code, out, _ = self.w.run("become-room", "--yes")
        self.assertEqual(code, 0)
        self.assertIn("already a room", out)
        self.assertEqual(self.w.run("update", str(self.w.release()), "--unsigned")[0], 0)
        self.assertEqual(self.w.state()["trial"]["phase"], "armed")

    def test_a_room_is_already_a_room(self):
        self.become("--yes")
        code, out, _ = self.w.run("become-room", "--yes")
        self.assertEqual(code, 0)
        self.assertIn("already a room", out)
        code, out, _ = self.become("--dry-run")
        self.assertEqual(json.loads(out)["steps"], [])

    def test_the_event_is_kept_when_the_room_has_release_state(self):
        self.w.run("stage", str(self.w.release()), "--unsigned", "--allow-server-role")
        self.w.run("discard")
        self.assertEqual(self.become("--yes")[0], 0)
        self.assertEqual(self.w.state()["events"][-1]["event"], "became-room")

    def test_no_release_state_is_created(self):
        self.become("--yes")
        self.assertFalse((self.w.esp / "smartroom-release/state.json").exists())

    def test_a_pending_trial_refuses(self):
        self.assertEqual(self.w.run("update", str(self.w.release()), "--unsigned", "--allow-server-role")[0], 0)
        before = tree(self.w.prefix)
        code, out, _ = self.become("--yes")
        self.assertEqual(code, 1)
        self.assertEqual(self.w.error(out)["code"], "trial-pending")
        self.assertEqual(tree(self.w.prefix), before)

    def test_a_directory_at_the_mark_is_unsafe(self):
        mark = self.w.prefix / "etc/smartroom/server-role"
        mark.unlink()
        mark.mkdir()
        code, out, _ = self.become("--yes")
        self.assertEqual(self.w.error(out)["code"], "unsafe")
        self.assertTrue(mark.is_dir())
        self.assertTrue(self.w.enabled("smartroom-server.service"))

    def test_a_link_at_the_mark_is_removed_not_followed(self):
        target = self.w.tmp / "elsewhere"
        target.write_text("keep\n")
        mark = self.w.prefix / "etc/smartroom/server-role"
        mark.unlink()
        mark.symlink_to(target)
        self.assertEqual(self.become("--yes")[0], 0)
        self.assertFalse(os.path.lexists(mark))
        self.assertEqual(target.read_text(), "keep\n")

    def test_a_unit_that_will_not_stop_keeps_the_mark(self):
        with mock.patch.object(self.w.host, "unit_state",
                               lambda unit: (unit == "smartroom-server.service", False)):
            code, out, _ = self.become("--yes")
        self.assertEqual(code, 1)
        error = self.w.error(out)
        self.assertEqual(error["code"], "not-clean")
        self.assertIn("smartroom-server.service is active", error["message"])
        self.assertTrue(sr.is_server_role(self.w.host))
        self.assertEqual(self.w.run("channel", "production")[0], 4)

    def test_notes_say_what_is_left_to_a_person(self):
        (self.w.prefix / "etc/smartroom/unit-role").write_text("test\n")
        (self.w.prefix / "var/lib/smartroom-server").mkdir(parents=True)
        doc = json.loads(self.become("--dry-run")[1])
        notes = " ".join(doc["notes"])
        self.assertEqual(doc["unitRole"], "test")
        self.assertIn("unit role is test", notes)
        self.assertIn("/var/lib/smartroom-server", notes)
        self.assertIn("Room Controller is not installed", notes)
        (self.w.prefix / "opt/smartroom/room-controller").mkdir(parents=True)
        (self.w.prefix / "etc/smartroom/unit-role").write_text("room\n")
        doc = json.loads(self.become("--dry-run")[1])
        self.assertEqual(doc["notes"], ["server data is left in place and is not carried by the next update: "
                                        "/var/lib/smartroom-server"])

    def test_server_data_is_never_deleted(self):
        data = self.w.prefix / "opt/smartroom-server/app.js"
        data.parent.mkdir(parents=True)
        data.write_text("app\n")
        self.assertEqual(self.become("--yes")[0], 0)
        self.assertEqual(data.read_text(), "app\n")

    def test_timers_disabled_and_empty_server_conf_removed(self):
        self.w.unit("smartroom-server-backup.timer")
        (self.extras / "server.conf").write_text("profile server\n")
        code, out, _ = self.become("--yes")
        self.assertEqual(code, 0, out)
        self.assertFalse(self.w.enabled("smartroom-server-backup.timer"))
        self.assertFalse((self.extras / "server.conf").exists())
        self.assertTrue((self.extras / "use.conf").exists())

    def test_become_room_takes_release_lock(self):
        import fcntl
        run_dir = self.w.prefix / "run/smartroom-release"
        run_dir.mkdir(parents=True, exist_ok=True)
        lock_file = open(run_dir / "top.lock", "a+")
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            with mock.patch.object(sr, "TOP_LOCK_WAIT", 0.0):
                code, out, _ = self.become("--yes")
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            lock_file.close()
        self.assertEqual(code, 1)
        self.assertEqual(self.w.error(out)["code"], "busy")
        self.assertTrue(sr.is_server_role(self.w.host))


class LiveHost(unittest.TestCase):
    """The systemctl branch of Host, with run() recorded instead of executed."""

    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="srel-live-")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.root = Path(tmp)
        self.host = sr.Host("")
        self.host.p = lambda absolute: Path(str(self.root) + absolute)
        self.calls = []
        self.answers = {}

        def run(argv, check=True, input=None, env=None):
            self.calls.append(argv)
            code, out = self.answers.get(tuple(argv), (0, b""))
            if check and code:
                raise sr.Fail(f"{argv} failed")
            return subprocess.CompletedProcess(argv, code, out, b"")
        self.host.run = run

    def test_units_come_from_files_and_from_systemd(self):
        system = self.root / "usr/lib/systemd/system"
        system.mkdir(parents=True)
        (system / "smartroom-server.service").write_text("")
        (system / "smartroom-runner-@.service").write_text("")
        (system / "smartroom-server.service.d").mkdir()
        listing = (b"smartroom-runner-build.service loaded active running Runner\n"
                   b"other.service loaded active running x\n")
        self.answers[("systemctl", "list-units", "--all", "--plain", "--no-legend", "--no-pager",
                      *sr.SERVER_UNIT_PATTERNS)] = (0, listing)
        self.assertEqual(self.host.units_matching(sr.SERVER_UNIT_PATTERNS),
                         ["smartroom-runner-build.service", "smartroom-server.service"])

    def test_state_and_stop(self):
        unit = "smartroom-server.service"
        self.answers[("systemctl", "is-active", "--quiet", unit)] = (0, b"")
        self.answers[("systemctl", "is-enabled", unit)] = (0, b"enabled\n")
        self.assertEqual(self.host.unit_state(unit), (True, True))
        self.answers[("systemctl", "is-active", "--quiet", unit)] = (3, b"")
        self.answers[("systemctl", "is-enabled", unit)] = (1, b"disabled\n")
        self.assertEqual(self.host.unit_state(unit), (False, False))
        self.answers[("systemctl", "is-enabled", unit)] = (0, b"static\n")
        self.assertEqual(self.host.unit_state(unit), (False, False))
        self.calls.clear()
        self.host.stop_and_disable(unit)
        self.assertEqual(self.calls, [["systemctl", "stop", unit], ["systemctl", "disable", unit]])

    def test_a_stop_that_fails_is_an_error(self):
        unit = "smartroom-server.service"
        self.answers[("systemctl", "stop", unit)] = (1, b"")
        with self.assertRaises(sr.Fail):
            self.host.stop_and_disable(unit)


if __name__ == "__main__":
    unittest.main()
