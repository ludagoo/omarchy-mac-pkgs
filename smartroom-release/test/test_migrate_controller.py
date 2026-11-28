"""The pre-rename Room Controller layout moves once, and only after the package itself is renamed."""

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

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

    def test_an_old_package_is_left_until_it_updates(self):
        mod = self.mod
        old = self.root / mod.OLD["dir"].lstrip("/")
        (old / mod.OLD_PACKAGE).mkdir(parents=True)
        (old / "marker").write_text("stay\n")
        self.assertEqual(mod.migrate(self.root), [])
        self.assertTrue((old / "marker").is_file())
        self.assertFalse((self.root / mod.NEW["dir"].lstrip("/")).exists())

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
