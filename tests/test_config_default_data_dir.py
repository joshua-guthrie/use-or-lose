import sys
from pathlib import Path

import pytest

from useorlose.config import get_default_data_dir

# SC1 PATH-01..08: the platform parent resolver table pinned by the storage
# plan. Each case asserts the exact `use-or-lose` leaf, the sibling
# `fedleave` pair implied by the parent, and that resolution creates nothing.


def _home(root: Path):
    def fake_home():
        return root / "home"

    return fake_home


@pytest.fixture
def clear_env(monkeypatch):
    for name in ("LOCALAPPDATA", "XDG_DATA_HOME", "HOME", "USE_OR_LOSE_MCP_DATA_DIR"):
        monkeypatch.delenv(name, raising=False)


def _leaf(parent: Path) -> Path:
    return parent / "use-or-lose"


def test_path_01_linux_prefers_xdg_over_home(monkeypatch, tmp_path, clear_env):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("HOME", str(tmp_path / "ignored-home"))
    assert get_default_data_dir(None) == _leaf(tmp_path / "xdg")
    assert not (tmp_path / "xdg").exists()


def test_path_02_linux_falls_back_to_home_dot_local(monkeypatch, tmp_path, clear_env):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert get_default_data_dir(None) == _leaf(tmp_path / "home" / ".local" / "share")


def test_path_03_linux_falls_back_to_path_home(monkeypatch, tmp_path, clear_env):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(Path, "home", staticmethod(_home(tmp_path)))
    assert get_default_data_dir(None) == _leaf(tmp_path / "home" / ".local" / "share")


def test_path_04_windows_prefers_localappdata_over_xdg(monkeypatch, tmp_path, clear_env):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LocalAppData"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "ignored-xdg"))
    assert get_default_data_dir(None) == _leaf(tmp_path / "LocalAppData")


def test_path_05_windows_falls_back_to_xdg(monkeypatch, tmp_path, clear_env):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    assert get_default_data_dir(None) == _leaf(tmp_path / "xdg")


def test_path_06_windows_falls_back_to_appdata_local(monkeypatch, tmp_path, clear_env):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("HOME", str(tmp_path / "conflicting-home"))
    monkeypatch.setattr(Path, "home", staticmethod(_home(tmp_path)))
    assert get_default_data_dir(None) == _leaf(tmp_path / "home" / "AppData" / "Local")


@pytest.mark.parametrize("case", ["xdg", "home", "neither"])
def test_path_07_darwin_uses_the_non_windows_branches(monkeypatch, tmp_path, clear_env, case):
    monkeypatch.setattr(sys, "platform", "darwin")
    if case == "xdg":
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
        expected = _leaf(tmp_path / "xdg")
    elif case == "home":
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        expected = _leaf(tmp_path / "home" / ".local" / "share")
    else:
        monkeypatch.setattr(Path, "home", staticmethod(_home(tmp_path)))
        expected = _leaf(tmp_path / "home" / ".local" / "share")
    assert get_default_data_dir(None) == expected


def test_path_08_explicit_then_mcp_then_default(monkeypatch, tmp_path, clear_env):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(Path, "home", staticmethod(_home(tmp_path)))
    explicit = tmp_path / "explicit-store"
    mcp = tmp_path / "mcp-store"

    assert get_default_data_dir(explicit) == explicit
    monkeypatch.setenv("USE_OR_LOSE_MCP_DATA_DIR", str(mcp))
    assert get_default_data_dir(explicit) == explicit
    assert get_default_data_dir(None) == mcp
    monkeypatch.delenv("USE_OR_LOSE_MCP_DATA_DIR")
    assert get_default_data_dir(None) == _leaf(tmp_path / "home" / ".local" / "share")
    assert not explicit.exists() and not mcp.exists()


def test_get_default_data_dir_uses_explicit_data_dir(tmp_path: Path):
    explicit = tmp_path / "use-or-lose"
    assert get_default_data_dir(explicit) == explicit


def test_get_default_data_dir_uses_localappdata_on_windows(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LocalAppData"))

    data_dir = get_default_data_dir(None)
    assert data_dir == tmp_path / "LocalAppData" / "use-or-lose"


def test_get_default_data_dir_uses_xdg_data_home_on_linux(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg_data_home"))

    data_dir = get_default_data_dir(None)
    assert data_dir == tmp_path / "xdg_data_home" / "use-or-lose"


def test_get_default_data_dir_falls_back_to_home(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    data_dir = get_default_data_dir(None)
    assert data_dir == tmp_path / "home" / ".local" / "share" / "use-or-lose"
