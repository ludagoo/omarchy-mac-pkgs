#!/usr/bin/env python3
"""Pre-rename Room Controller names.

New trees use /opt/smartroom/room-controller, smartroom-controller.service,
and /opt/smartroom/config/room-controller.json. This module is the only
place those previous names are spelled. smartroom-migrate-controller and
smartroom-release call it.

A directory is moved only when it already holds the renamed package
(smartroom_controller/). A package that is still the previous module stays
on the old layout until it updates itself. A second run changes nothing.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

OLD = {
    "dir": "/opt/smartroom/agent",
    "prev": "/opt/smartroom/agent-prev",
    "next": "/opt/smartroom/agent-next",
    "config": "/opt/smartroom/config/agent.json",
    "log": "/opt/smartroom/logs/agent.log",
    "unit": "smartroom-agent.service",
    "unit_file": "/etc/systemd/system/smartroom-agent.service",
    "unit_dir": "/etc/systemd/system/smartroom-agent.service.d",
    "wants": "/etc/systemd/system/multi-user.target.wants/smartroom-agent.service",
    "wrapper": "/opt/smartroom/bin/smartroom-agent",
    "install_sha_key": "SMARTROOM_AGENT_INSTALL_SHA256",
    "config_env": "SMARTROOM_AGENT_CONFIG",
}

NEW = {
    "dir": "/opt/smartroom/room-controller",
    "prev": "/opt/smartroom/room-controller-prev",
    "next": "/opt/smartroom/room-controller-next",
    "config": "/opt/smartroom/config/room-controller.json",
    "log": "/opt/smartroom/logs/room-controller.log",
    "unit": "smartroom-controller.service",
    "unit_file": "/etc/systemd/system/smartroom-controller.service",
    "unit_dir": "/etc/systemd/system/smartroom-controller.service.d",
    "wants": "/etc/systemd/system/multi-user.target.wants/smartroom-controller.service",
    "wrapper": "/opt/smartroom/bin/smartroom-controller",
    "install_sha_key": "SMARTROOM_CONTROLLER_INSTALL_SHA256",
    "config_env": "SMARTROOM_CONTROLLER_CONFIG",
    "package_unit": "install/smartroom-controller.service",
    "package_wrapper": "install/smartroom-controller.sh",
}

# Room drop-ins the release moves. Image drop-ins (snapshot helper, serial,
# wayland wait) ship in the new unit directory and are not carried across.
DROPINS = (
    "kiosk-user.conf",
    "serial-groups.conf",
    "server-url.conf",
    "clear-wayland-wait.conf",
)

PACKAGE_DIR = "smartroom_controller"
OLD_PACKAGE = "smartroom_agent"


def drift_globs() -> list[str]:
    """Old paths still count as the Room Controller until a release moves them."""
    return [
        OLD["dir"] + "/**",
        OLD["dir"],
        OLD["prev"] + "/**",
        OLD["prev"],
        OLD["unit_file"],
        OLD["wants"],
        OLD["unit_dir"] + "/**",
    ]


def carry_paths() -> list[str]:
    """Old paths an update still copies, so the migration has something to move."""
    return [OLD["dir"], OLD["prev"], OLD["unit_file"], OLD["wants"]] + [
        OLD["unit_dir"] + "/" + name for name in DROPINS
    ]


def _under(root: Path, abs_path: str) -> Path:
    if root == Path("/"):
        return Path(abs_path)
    return root / abs_path.lstrip("/")


def _rename(src: Path, dest: Path, actions: list[str]) -> None:
    if not src.exists() and not src.is_symlink():
        return
    if dest.exists() or dest.is_symlink():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    src.rename(dest)
    actions.append(f"mv {src} {dest}")


def _install_file(src: Path, dest: Path, mode: int, actions: list[str]) -> None:
    if not src.is_file():
        return
    data = src.read_bytes()
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and dest.read_bytes() == data and (dest.stat().st_mode & 0o777) == mode:
        return
    dest.write_bytes(data)
    dest.chmod(mode)
    actions.append(f"install {dest}")


def _remove(path: Path, actions: list[str]) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
        actions.append(f"rm {path}")
    elif path.is_dir():
        shutil.rmtree(path)
        actions.append(f"rm {path}")


def migrate(root: Path | str) -> list[str]:
    """Move one root from the old layout to the new one. Idempotent."""
    root = Path(root)
    live = root == Path("/")
    actions: list[str] = []
    old_dir = _under(root, OLD["dir"])
    new_dir = _under(root, NEW["dir"])
    renamed_pkg = (old_dir / PACKAGE_DIR).is_dir()
    already = (new_dir / PACKAGE_DIR).is_dir()
    if not renamed_pkg and not already:
        return actions
    if live and renamed_pkg:
        subprocess.run(["systemctl", "stop", OLD["unit"]], check=False)
    if renamed_pkg and not already:
        if new_dir.is_dir() and not new_dir.is_symlink() and not any(new_dir.iterdir()):
            new_dir.rmdir()
        _rename(old_dir, new_dir, actions)
        _rename(_under(root, OLD["prev"]), _under(root, NEW["prev"]), actions)
        _remove(_under(root, OLD["next"]), actions)
        _rename(_under(root, OLD["config"]), _under(root, NEW["config"]), actions)
        _rename(_under(root, OLD["log"]), _under(root, NEW["log"]), actions)
    pkg = new_dir if (new_dir / PACKAGE_DIR).is_dir() else old_dir
    new_unit = _under(root, NEW["unit_file"])
    _install_file(pkg / NEW["package_unit"], new_unit, 0o644, actions)
    wrapper = _under(root, NEW["wrapper"])
    _install_file(pkg / NEW["package_wrapper"], wrapper, 0o755, actions)
    old_drop = _under(root, OLD["unit_dir"])
    new_drop = _under(root, NEW["unit_dir"])
    if old_drop.is_dir():
        new_drop.mkdir(parents=True, exist_ok=True)
        for name in DROPINS:
            _rename(old_drop / name, new_drop / name, actions)
    if new_unit.is_file():
        wants = _under(root, NEW["wants"])
        wants.parent.mkdir(parents=True, exist_ok=True)
        target = "../" + NEW["unit"]
        if wants.is_symlink() and os.readlink(wants) == target:
            pass
        else:
            if wants.is_symlink() or wants.exists():
                wants.unlink()
            wants.symlink_to(target)
            actions.append(f"wants {wants}")
        for stale in (
            _under(root, OLD["unit_file"]),
            _under(root, OLD["wants"]),
            _under(root, OLD["wrapper"]),
        ):
            _remove(stale, actions)
        if old_drop.is_dir() and not any(old_drop.iterdir()):
            old_drop.rmdir()
            actions.append(f"rmdir {old_drop}")
    if live and actions:
        subprocess.run(["systemctl", "daemon-reload"], check=False)
        if new_unit.is_file():
            subprocess.run(["systemctl", "enable", NEW["unit"]], check=False)
    return actions


def _env_lines(text: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip().rstrip("\r")
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        if line.startswith("Environment="):
            line = line[len("Environment="):]
        key, val = line.split("=", 1)
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        found[key.strip()] = val.strip()
    return found


def install_sha_from_text(text: str) -> str:
    """New pin key wins. The previous key is accepted when the new one is absent."""
    found = _env_lines(text)
    sha = found.get(NEW["install_sha_key"]) or found.get(OLD["install_sha_key"]) or ""
    return sha.lower()


def config_path(root: Path | str) -> str:
    """Existing config file: explicit env, then the new path, then the old one."""
    root = Path(root)
    for key in (NEW["config_env"], OLD["config_env"]):
        chosen = os.environ.get(key, "").strip()
        if not chosen or not Path(chosen).is_file():
            continue
        # An env path on this machine must not redirect a different root.
        if root == Path("/") or Path(chosen).is_relative_to(root):
            return chosen
    new = _under(root, NEW["config"])
    old = _under(root, OLD["config"])
    if new.is_file():
        return str(new)
    if old.is_file():
        return str(old)
    return str(new)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    root = "/"
    if args and args[0] == "--root":
        if len(args) < 3:
            print("usage: smartroom-migrate-controller [--root DIR] boot", file=sys.stderr)
            return 2
        root = args[1]
        args = args[2:]
    cmd = args[0] if args else "boot"
    if cmd == "boot":
        for line in migrate(root):
            print(line)
        return 0
    if cmd == "install-sha":
        if len(args) != 2:
            return 2
        print(install_sha_from_text(Path(args[1]).read_text(encoding="utf-8", errors="replace")))
        return 0
    if cmd == "config":
        print(config_path(args[1] if len(args) > 1 else "/"))
        return 0
    if cmd == "env-sha":
        print(os.environ.get(OLD["install_sha_key"], "").strip().lower())
        return 0
    print(f"unknown command {cmd}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
