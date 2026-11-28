"""The pre-rename Room Controller layout moves once, and only after the package itself is renamed."""

import importlib.util
import io
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
MODULE = HERE.parent / "lib" / "controller_legacy.py"


def load():
    spec = importlib.util.spec_from_file_location("controller_legacy", MODULE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class MigrateController(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.mod = load()

    def tearDown(self):
        self.tmp.cleanup()

    def _plant_image_dropins(self):
        mod = self.mod
        new_drop = self.root / mod.NEW["unit_dir"].lstrip("/")
        new_drop.mkdir(parents=True, exist_ok=True)
        for name in mod.IMAGE_DROPINS:
            (new_drop / name).write_text(f"[Service]\n# {name}\n")

    def _plant_renamed(self):
        mod = self.mod
        old = self.root / mod.OLD["dir"].lstrip("/")
        (old / mod.PACKAGE_DIR).mkdir(parents=True)
        install = old / "install"
        install.mkdir(parents=True)
        (install / "smartroom-controller.service").write_text("[Unit]\n")
        (install / "smartroom-controller.sh").write_text("#!/bin/sh\n")
        (old / "marker").write_text("kept\n")
        prev = self.root / mod.OLD["prev"].lstrip("/")
        prev.mkdir(parents=True)
        (prev / "old").write_text("prev\n")
        nxt = self.root / mod.OLD["next"].lstrip("/")
        nxt.mkdir(parents=True)
        (nxt / "drop-me").write_text("x\n")
        cfg = self.root / mod.OLD["config"].lstrip("/")
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text("{}\n")
        log = self.root / mod.OLD["log"].lstrip("/")
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("log\n")
        drop = self.root / mod.OLD["unit_dir"].lstrip("/")
        drop.mkdir(parents=True)
        (drop / mod.DROPINS[0]).write_text("kiosk\n")
        (drop / "other.conf").write_text("stay\n")
        unit = self.root / mod.OLD["unit_file"].lstrip("/")
        unit.parent.mkdir(parents=True, exist_ok=True)
        unit.write_text("old-unit\n")
        wants = self.root / mod.OLD["wants"].lstrip("/")
        wants.parent.mkdir(parents=True, exist_ok=True)
        wants.symlink_to("../" + mod.OLD["unit"])
        wrapper = self.root / mod.OLD["wrapper"].lstrip("/")
        wrapper.parent.mkdir(parents=True, exist_ok=True)
        wrapper.write_text("old\n")

    def test_renamed_package_moves_and_a_second_run_is_quiet(self):
        mod = self.mod
        self._plant_image_dropins()
        self._plant_renamed()
        actions = mod.migrate(self.root)
        self.assertGreaterEqual(len(actions), 8)
        new = self.root / mod.NEW["dir"].lstrip("/")
        self.assertEqual((new / "marker").read_text(), "kept\n")
        self.assertTrue((self.root / mod.NEW["prev"].lstrip("/") / "old").is_file())
        self.assertFalse((self.root / mod.OLD["next"].lstrip("/")).exists())
        self.assertTrue((self.root / mod.NEW["config"].lstrip("/")).is_file())
        self.assertTrue((self.root / mod.NEW["log"].lstrip("/")).is_file())
        self.assertEqual(
            (self.root / mod.NEW["unit_dir"].lstrip("/") / mod.DROPINS[0]).read_text(),
            "kiosk\n",
        )
        self.assertTrue((self.root / mod.OLD["unit_dir"].lstrip("/") / "other.conf").is_file())
        self.assertTrue((self.root / mod.NEW["unit_file"].lstrip("/")).is_file())
        self.assertFalse((self.root / mod.OLD["unit_file"].lstrip("/")).exists())
        self.assertFalse((self.root / mod.OLD["wrapper"].lstrip("/")).exists())
        link = self.root / mod.NEW["wants"].lstrip("/")
        self.assertEqual(os.readlink(link), "../" + mod.NEW["unit"])
        self.assertEqual(mod.migrate(self.root), [])

    def test_an_old_package_keeps_image_dropins_until_it_updates(self):
        mod = self.mod
        self._plant_image_dropins()
        old = self.root / mod.OLD["dir"].lstrip("/")
        (old / mod.OLD_PACKAGE).mkdir(parents=True)
        (old / "marker").write_text("stay\n")
        old_unit = self.root / mod.OLD["unit_file"].lstrip("/")
        old_unit.parent.mkdir(parents=True, exist_ok=True)
        old_unit.write_text("[Unit]\n")

        actions = mod.migrate(self.root)
        self.assertEqual(len(actions), len(mod.IMAGE_DROPINS))
        self.assertTrue((old / "marker").is_file())
        self.assertFalse((self.root / mod.NEW["dir"].lstrip("/")).exists())
        old_drop = self.root / mod.OLD["unit_dir"].lstrip("/")
        new_drop_name = Path(mod.NEW["unit_dir"]).name
        for name in mod.IMAGE_DROPINS:
            link = old_drop / name
            self.assertTrue(link.is_symlink(), f"missing mirrored drop-in {name}")
            self.assertEqual(os.readlink(link), f"../{new_drop_name}/{name}")
        # Idempotent while unrenamed.
        self.assertEqual(mod.migrate(self.root), [])

        # Once the controller self-updates to the renamed package, mirrored
        # drop-ins are cleaned up and the old drop-in directory is removed.
        (old / mod.PACKAGE_DIR).mkdir()
        install = old / "install"
        install.mkdir()
        (install / "smartroom-controller.service").write_text("[Unit]\n")
        (install / "smartroom-controller.sh").write_text("#!/bin/sh\n")
        actions = mod.migrate(self.root)
        self.assertTrue(actions)
        self.assertFalse(old_drop.exists())
        self.assertTrue((self.root / mod.NEW["unit_file"].lstrip("/")).is_file())

    def test_live_boot_starts_new_unit_after_daemon_reload(self):
        mod = self.mod
        self._plant_renamed()
        calls = []

        def fake_run(argv, check=False):
            calls.append(list(argv))
            rc = 0 if argv[:2] == ["systemctl", "is-active"] else 0
            return subprocess.CompletedProcess(argv, rc)

        actions = mod.migrate(self.root, live=True, runner=fake_run)
        self.assertTrue(actions)
        self.assertEqual(
            calls,
            [
                ["systemctl", "is-active", "--quiet", mod.OLD["unit"]],
                ["systemctl", "stop", "--no-block", mod.OLD["unit"]],
                ["systemctl", "daemon-reload"],
                ["systemctl", "enable", mod.NEW["unit"]],
                ["systemctl", "start", "--no-block", mod.NEW["unit"]],
            ],
        )

    def test_live_boot_skips_stop_when_old_unit_is_inactive(self):
        mod = self.mod
        self._plant_renamed()
        calls = []

        def fake_run(argv, check=False):
            calls.append(list(argv))
            rc = 3 if argv[:2] == ["systemctl", "is-active"] else 0
            return subprocess.CompletedProcess(argv, rc)

        mod.migrate(self.root, live=True, runner=fake_run)
        self.assertEqual(
            calls,
            [
                ["systemctl", "is-active", "--quiet", mod.OLD["unit"]],
                ["systemctl", "daemon-reload"],
                ["systemctl", "enable", mod.NEW["unit"]],
                ["systemctl", "start", "--no-block", mod.NEW["unit"]],
            ],
        )

    def test_non_empty_destination_aborts_without_deleting_old_unit(self):
        mod = self.mod
        self._plant_renamed()
        new_dir = self.root / mod.NEW["dir"].lstrip("/")
        new_dir.mkdir(parents=True)
        (new_dir / "leftover").write_text("busy\n")
        err = io.StringIO()
        with redirect_stderr(err):
            actions = mod.migrate(self.root)
        self.assertEqual(actions, [])
        self.assertIn("not empty", err.getvalue())
        self.assertTrue((self.root / mod.OLD["dir"].lstrip("/") / "marker").is_file())
        self.assertTrue((self.root / mod.OLD["unit_file"].lstrip("/")).is_file())
        self.assertFalse((self.root / mod.NEW["unit_file"].lstrip("/")).exists())

    def test_missing_package_unit_aborts_before_mutating_paths(self):
        mod = self.mod
        self._plant_renamed()
        (self.root / mod.OLD["dir"].lstrip("/") / "install/smartroom-controller.service").unlink()
        err = io.StringIO()
        with redirect_stderr(err):
            actions = mod.migrate(self.root)
        self.assertEqual(actions, [])
        self.assertIn("missing", err.getvalue())
        self.assertTrue((self.root / mod.OLD["dir"].lstrip("/") / "marker").is_file())
        self.assertTrue((self.root / mod.OLD["config"].lstrip("/")).is_file())
        self.assertTrue((self.root / mod.OLD["unit_dir"].lstrip("/") / mod.DROPINS[0]).is_file())
        self.assertTrue((self.root / mod.OLD["unit_file"].lstrip("/")).is_file())

    def test_symlink_shim_migrates_config_and_log_without_stopping_old_unit(self):
        mod = self.mod
        new_dir = self.root / mod.NEW["dir"].lstrip("/")
        (new_dir / mod.PACKAGE_DIR).mkdir(parents=True)
        install = new_dir / "install"
        install.mkdir()
        (install / "smartroom-controller.service").write_text("[Unit]\n")
        (install / "smartroom-controller.sh").write_text("#!/bin/sh\n")
        old_dir = self.root / mod.OLD["dir"].lstrip("/")
        old_dir.symlink_to("room-controller")
        cfg = self.root / mod.OLD["config"].lstrip("/")
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text('{"roomId":"r1"}\n')
        log = self.root / mod.OLD["log"].lstrip("/")
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("line\n")
        calls = []

        def fake_run(argv, check=False):
            calls.append(list(argv))
            return subprocess.CompletedProcess(argv, 0)

        actions = mod.migrate(self.root, live=True, runner=fake_run)
        self.assertTrue(actions)
        self.assertTrue((self.root / mod.NEW["config"].lstrip("/")).is_file())
        self.assertTrue((self.root / mod.NEW["log"].lstrip("/")).is_file())
        self.assertFalse(any("stop" in c for c in calls), f"unexpected stop call: {calls}")

    def test_wrapper_preserves_controller_directory_ownership(self):
        mod = self.mod
        self._plant_renamed()
        chown_calls = []

        def fake_chown(path, uid, gid):
            chown_calls.append((Path(path), uid, gid))

        target_uid = 2001 if os.getuid() != 2001 else 2002
        target_gid = 2001 if os.getgid() != 2001 else 2002
        with (
            mock.patch.object(mod, "_dir_owner", return_value=(target_uid, target_gid)),
            mock.patch("os.geteuid", return_value=0),
            mock.patch("os.chown", side_effect=fake_chown),
        ):
            mod.migrate(self.root)
        wrapper = self.root / mod.NEW["wrapper"].lstrip("/")
        self.assertIn((wrapper, target_uid, target_gid), chown_calls)
        self.assertIn((wrapper.parent, target_uid, target_gid), chown_calls)

    def test_pin_prefers_the_new_key(self):
        mod = self.mod
        text = (
            f'{mod.OLD["install_sha_key"]}="AABB"\n'
            f'{mod.NEW["install_sha_key"]}=cc\n'
        )
        self.assertEqual(mod.install_sha_from_text(text), "cc")
        self.assertEqual(
            mod.install_sha_from_text(f'{mod.OLD["install_sha_key"]}=DD\n'),
            "dd",
        )

    def test_carry_list_still_names_the_old_tree(self):
        import importlib.machinery
        tool = HERE.parent / "bin" / "smartroom-release"
        loader = importlib.machinery.SourceFileLoader("smartroom_release_migrate", str(tool))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        sr = importlib.util.module_from_spec(spec)
        loader.exec_module(sr)
        entries = sr.carry_entries(sr.Host(prefix=str(self.root)))
        for path in self.mod.carry_paths():
            self.assertIn(path, entries)
