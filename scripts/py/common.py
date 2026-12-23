"""Shared paths, INI config loader, and XSA/tool helpers for Vitis-free ZynqMP builds."""

from __future__ import annotations

import os
import re
import shutil
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional


REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = REPO_ROOT / "config" / "project.cfg"
TOOLS_DIR = REPO_ROOT / "tools"
HW_DIR = REPO_ROOT / "hw"
BUILD_DIR = REPO_ROOT / "build"
PLATFORM_DIR = BUILD_DIR / "platform"
APP_BUILD_DIR = BUILD_DIR / "app"
OUT_DIR = BUILD_DIR / "out"
HW_EXTRACT_DIR = BUILD_DIR / "hw"


def say(msg: str) -> None:
    print(f"==> {msg}", flush=True)


def warn(msg: str) -> None:
    print(f"WARNING: {msg}", file=sys.stderr, flush=True)


def die(msg: str) -> None:
    print(f"ERROR: {msg}", file=sys.stderr, flush=True)
    sys.exit(1)


@dataclass
class ToolPaths:
    python: Path
    ninja: Path
    gcc: Path
    gxx: Path
    ar: Path
    size: Path
    objcopy: Path
    objdump: Path
    embeddedsw: Path


def get_tools() -> ToolPaths:
    gcc_bin = TOOLS_DIR / "arm-gnu-toolchain" / "bin"
    ext = ".exe" if os.name == "nt" else ""
    tools = ToolPaths(
        python=TOOLS_DIR / "python" / f"python{ext}",
        ninja=TOOLS_DIR / "ninja" / f"ninja{ext}",
        gcc=gcc_bin / f"aarch64-none-elf-gcc{ext}",
        gxx=gcc_bin / f"aarch64-none-elf-g++{ext}",
        ar=gcc_bin / f"aarch64-none-elf-ar{ext}",
        size=gcc_bin / f"aarch64-none-elf-size{ext}",
        objcopy=gcc_bin / f"aarch64-none-elf-objcopy{ext}",
        objdump=gcc_bin / f"aarch64-none-elf-objdump{ext}",
        embeddedsw=TOOLS_DIR / "embeddedsw",
    )
    missing = []
    for name, path in [
        ("Arm GCC (aarch64-none-elf-gcc)", tools.gcc),
        ("Ninja", tools.ninja),
        ("Xilinx EmbeddedSW", tools.embeddedsw / "lib" / "bsp" / "standalone"),
    ]:
        if not path.exists():
            missing.append(f"  - {name}: {path}")
    if missing:
        die(
            "Portable tools are not installed yet. Run .\\setup.bat first.\n"
            + "\n".join(missing)
        )
    return tools


class ProjectConfig:
    """Minimal INI parser matching config/project.cfg (supports inline # comments)."""

    def __init__(self, path: Path = CONFIG_PATH) -> None:
        self.path = path
        self.data: Dict[str, Dict[str, str]] = {}
        if not path.exists():
            die(f"Config file not found: {path}")
        section = ""
        for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            line = raw.strip()
            if not line or line.startswith(("#", ";")):
                continue
            m_sec = re.match(r"^\[(.+)\]$", line)
            if m_sec:
                section = re.sub(r"\s+", " ", m_sec.group(1).strip())
                self.data.setdefault(section, {})
                continue
            m_kv = re.match(r"^([^=]+)=(.*)$", line)
            if not m_kv:
                die(f"{path}:{lineno}: expected 'key = value', got: {line}")
            key = m_kv.group(1).strip()
            val = re.sub(r"\s+#.*$", "", m_kv.group(2)).strip()
            self.data.setdefault(section, {})[key] = val

    def get(self, section: str, key: str, default: str = "") -> str:
        val = self.data.get(section, {}).get(key, "")
        return val if val != "" else default

    def get_list(self, section: str, key: str) -> List[str]:
        raw = self.get(section, key, "")
        return raw.split() if raw else []


def find_xsa(cfg: ProjectConfig) -> Path:
    setting = cfg.get("platform", "xsa", "auto")
    if setting.lower() == "auto":
        xsas = sorted(HW_DIR.glob("*.xsa"))
        if not xsas:
            die(f"No .xsa file found in {HW_DIR} - copy your Vivado .xsa file into hw\\")
        if len(xsas) > 1:
            names = ", ".join(p.name for p in xsas)
            die(
                f"Multiple .xsa files in hw\\ ({names}) - "
                "set 'xsa = hw/<file>.xsa' in config\\project.cfg"
            )
        return xsas[0].resolve()
    p = Path(setting)
    if not p.is_absolute():
        p = (REPO_ROOT / p).resolve()
    if not p.exists():
        die(f"XSA file not found: {p}")
    return p


def extract_xsa(xsa_path: Path, dest_dir: Path) -> Path:
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(xsa_path, "r") as zf:
            zf.extractall(dest_dir)
    except zipfile.BadZipFile:
        die(f"Invalid .xsa archive (not a valid ZIP): {xsa_path}")
    return dest_dir


def find_hwh(hw_dir: Path) -> Path:
    hwhs = sorted(hw_dir.rglob("*.hwh"))
    if not hwhs:
        die(f"No .hwh hardware handoff XML found inside extracted XSA ({hw_dir})")
    # Prefer top-level .hwh if multiple exist
    hwhs.sort(key=lambda p: (len(p.parts), p.name))
    return hwhs[0]


def parse_int(val: str, default: int = 0) -> int:
    if not val:
        return default
    s = str(val).strip().rstrip("UuLl")
    try:
        return int(s, 0)
    except ValueError:
        try:
            return int(float(s))
        except ValueError:
            return default


def parse_freq_hz(val: str, default: int = 0, mhz_hint: bool = False) -> int:
    """Convert a Vivado frequency parameter (Hz or MHz float string) to integer Hz."""
    if not val:
        return default
    s = str(val).strip()
    try:
        f = float(s)
    except ValueError:
        return default
    if f <= 0:
        return default
    if mhz_hint or f < 10_000.0:
        return int(round(f * 1_000_000.0))
    return int(round(f))


def ninja_escape(path: Path | str) -> str:
    """Escape a path for Ninja build files (forward slashes, escaped ':' and spaces)."""
    s = str(path).replace("\\", "/")
    return s.replace("$", "$$").replace(":", "$:").replace(" ", "$ ")
