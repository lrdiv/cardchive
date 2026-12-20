"""The packaging contract: what ends up on the device, and that it stays in sync."""
import os
import re
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PKG = ROOT / "packaging"
PREFIX = "/usr/share/APPLaunch"


def meta():
    out = {}
    for line in (PKG / "meta.env").read_text().splitlines():
        m = re.match(r'^([A-Z_]+)=(?:"(.*)"|(.*))$', line)
        if m:
            out[m.group(1)] = m.group(2) if m.group(2) is not None else m.group(3)
    return out


def test_version_matches_pyproject():
    pyproject = (ROOT / "pyproject.toml").read_text()
    version = re.search(r'^version = "([^"]+)"', pyproject, re.M).group(1)
    assert meta()["PKG_VERSION"] == version


def test_meta_points_at_what_stage_installs():
    m = meta()
    assert m["APP_EXEC"] == f"{PREFIX}/bin/{m['PKG_NAME']}"
    assert m["APP_ICON"] == f"share/images/{m['PKG_NAME']}.png"
    assert re.fullmatch(r"[a-z][a-z0-9.+-]+", m["PKG_NAME"])  # valid Debian name
    for dep in ("python3-pygame", "python3-requests", "mpv"):
        assert dep in m["PKG_DEPENDS"]


def test_icon_is_a_48px_png():
    data = (PKG / "icon.png").read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", data[16:24]) == (48, 48)


@pytest.mark.parametrize("script", ["launcher.sh", "postinst", "prerm"])
def test_shell_scripts_are_valid_posix_sh(script):
    assert (PKG / script).read_text().startswith("#!/bin/sh")
    subprocess.run(["sh", "-n", str(PKG / script)], check=True)


@pytest.mark.parametrize("script", ["stage.sh", "launcher.sh", "postinst", "prerm"])
def test_scripts_are_executable(script):
    assert os.access(PKG / script, os.X_OK)


def test_stage_installs_only_runtime_files():
    with tempfile.TemporaryDirectory() as stage:
        env = dict(os.environ, STAGE=stage, INSTALL_PREFIX=PREFIX,
                   APP_INSTALL_DIR=f"{PREFIX}/apps/cardchive", PKG_NAME="cardchive")
        subprocess.run([str(PKG / "stage.sh")], cwd=ROOT, env=env, check=True)
        files = {str(p.relative_to(stage)) for p in Path(stage).rglob("*") if p.is_file()}

    app = "usr/share/APPLaunch/apps/cardchive"
    expected = {f"{app}/{p.relative_to(ROOT)}" for p in (ROOT / "cardchive").rglob("*.py")
                if "__pycache__" not in p.parts}
    expected.add("usr/share/APPLaunch/bin/cardchive")
    assert files == expected
    assert f"{app}/cardchive/ui/app.py" in files and f"{app}/cardchive/__main__.py" in files
    assert not any("tests" in f or "smoke" in f or "fixtures" in f for f in files)


def test_launcher_is_installed_executable():
    with tempfile.TemporaryDirectory() as stage:
        env = dict(os.environ, STAGE=stage, INSTALL_PREFIX=PREFIX,
                   APP_INSTALL_DIR=f"{PREFIX}/apps/cardchive", PKG_NAME="cardchive")
        subprocess.run([str(PKG / "stage.sh")], cwd=ROOT, env=env, check=True)
        launcher = Path(stage) / "usr/share/APPLaunch/bin/cardchive"
        assert os.access(launcher, os.X_OK)
        assert oct(launcher.stat().st_mode & 0o777) == "0o755"
        py = Path(stage) / "usr/share/APPLaunch/apps/cardchive/cardchive/ui/app.py"
        assert oct(py.stat().st_mode & 0o777) == "0o644"


def run_launcher(tmp_path, **extra):
    """Run the launcher with a stub python3; dash is the device's /bin/sh."""
    stub = tmp_path / "python3"
    stub.write_text('#!/bin/sh\necho "app started driver=$SDL_VIDEODRIVER"\n')
    stub.chmod(0o755)
    env = {"PATH": f"{tmp_path}:/usr/bin:/bin",
           "CARDCHIVE_DRI_DIR": str(tmp_path / "dri"),
           "CARDCHIVE_LOG": str(tmp_path / "log"),
           "XDG_RUNTIME_DIR": str(tmp_path), **extra}
    return subprocess.run([shutil.which("dash") or "sh", str(PKG / "launcher.sh")],
                          env=env, capture_output=True, text=True)


def test_launcher_starts_when_log_is_unwritable(tmp_path):
    r = run_launcher(tmp_path, CARDCHIVE_LOG="/nonexistent/x.log",
                     SDL_VIDEODRIVER="dummy")
    assert r.returncode == 0, r.stderr


def test_launcher_fails_loudly_with_no_display(tmp_path):
    r = run_launcher(tmp_path)
    assert r.returncode == 1
    assert "no display" in (tmp_path / "log").read_text()


@pytest.mark.parametrize("card", ["card0", "card1"])
def test_launcher_uses_kmsdrm_for_any_card(tmp_path, card):
    (tmp_path / "dri").mkdir()
    (tmp_path / "dri" / card).touch()
    assert run_launcher(tmp_path).returncode == 0
    assert "app started driver=kmsdrm" in (tmp_path / "log").read_text()
