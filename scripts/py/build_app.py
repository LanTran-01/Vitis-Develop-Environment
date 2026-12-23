"""Compile all C/C++/Assembly sources under src/ and link against build/platform/lib/libxil.a -> .elf."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import (
    APP_BUILD_DIR,
    OUT_DIR,
    PLATFORM_DIR,
    REPO_ROOT,
    ProjectConfig,
    die,
    get_tools,
    ninja_escape,
    say,
)

C_EXTS = {".c"}
CXX_EXTS = {".cpp", ".cc", ".cxx"}
ASM_EXTS = {".s", ".S"}


def discover_sources(src_root: Path) -> tuple[List[Path], List[Path]]:
    """Return (source_files, include_dirs) recursively under src_root."""
    if not src_root.is_dir():
        die(f"Source directory not found: {src_root}")

    sources: List[Path] = []
    include_dirs: List[Path] = [src_root]

    for root, dirs, files in os.walk(src_root):
        # Skip hidden dirs like .git
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        rpath = Path(root)
        if rpath != src_root:
            include_dirs.append(rpath)
        for fname in sorted(files):
            if fname.startswith("."):
                continue
            fpath = rpath / fname
            if fpath.suffix in C_EXTS or fpath.suffix in CXX_EXTS or fpath.suffix in ASM_EXTS:
                sources.append(fpath)

    return sources, include_dirs


def find_linker_script(src_root: Path) -> Path:
    user_ld = src_root / "lscript.ld"
    if user_ld.exists():
        say(f"Using user linker script: {user_ld}")
        return user_ld
    plat_ld = PLATFORM_DIR / "lscript.ld"
    if not plat_ld.exists():
        die(f"Platform linker script missing ({plat_ld}) - run .\\scripts\\build_platform.bat first")
    return plat_ld


def main() -> None:
    parser = argparse.ArgumentParser(description="Build bare-metal ZynqMP Cortex-A53 .elf")
    parser.add_argument("--clean", action="store_true", help="Clean build/app before compiling")
    parser.add_argument("-v", "--verbose", action="store_true", help="Show full compiler commands")
    args = parser.parse_args()

    cfg = ProjectConfig()
    tools = get_tools()

    libxil = PLATFORM_DIR / "lib" / "libxil.a"
    plat_inc = PLATFORM_DIR / "include"
    if not libxil.exists() or not (plat_inc / "xparameters.h").exists():
        die("Platform has not been built yet - run .\\scripts\\build_platform.bat first")

    app_name = cfg.get("app", "name", "app")
    src_cfg = cfg.get("app", "src", "src")
    src_root = Path(src_cfg)
    if not src_root.is_absolute():
        src_root = (REPO_ROOT / src_root).resolve()

    build_mode = cfg.get("app", "build", "Debug").strip().lower()
    if build_mode not in ("debug", "release"):
        die(f"[app] build must be Debug or Release, got '{build_mode}'")

    sources, src_inc_dirs = discover_sources(src_root)
    if not sources:
        die(
            f"No C/C++/Assembly source files (.c/.cpp/.S) found under {src_root}.\n"
            "Paste your application source files into src\\ and run .\\scripts\\build_app.bat again."
        )

    lscript = find_linker_script(src_root)

    if args.clean and APP_BUILD_DIR.exists():
        say(f"Cleaning {APP_BUILD_DIR}")
        shutil.rmtree(APP_BUILD_DIR)
    APP_BUILD_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Extra include directories
    inc_dirs: List[Path] = [plat_inc] + src_inc_dirs
    for extra in cfg.get_list("app", "includes"):
        ep = Path(extra)
        if not ep.is_absolute():
            ep = (REPO_ROOT / ep).resolve()
        inc_dirs.append(ep)

    inc_flags = " ".join(f'-I"{str(d).replace(chr(92), "/")}"' for d in inc_dirs)
    def_flags = " ".join(f"-D{d}" for d in cfg.get_list("app", "defines"))
    opt_flags = "-O0 -g3" if build_mode == "debug" else "-O2 -DNDEBUG"

    common_flags = (
        f"-mcpu=cortex-a53 -march=armv8-a -DARMA53_64 "
        f"{opt_flags} -Wall -ffunction-sections -fdata-sections -MMD -MP "
        f"{def_flags} {inc_flags}"
    ).strip()

    extra_cflags = cfg.get("app", "cflags", "")
    extra_cxxflags = cfg.get("app", "cxxflags", "")
    extra_ldflags = cfg.get("app", "ldflags", "")
    extra_libs = cfg.get_list("app", "libs")

    has_cxx = any(s.suffix in CXX_EXTS for s in sources)
    linker = tools.gxx if has_cxx else tools.gcc

    lib_parts = ["-lxil"]
    if has_cxx:
        lib_parts.append("-lstdc++")
    for lib in extra_libs:
        if lib.startswith("-l"):
            lib_parts.append(lib)
        else:
            lib_parts.append(f"-l{lib}")
    lib_parts.extend(["-lgcc", "-lc"])
    lib_group = "-Wl,--start-group," + ",".join(lib_parts) + ",--end-group"

    elf_build = APP_BUILD_DIR / f"{app_name}.elf"
    elf_out = OUT_DIR / f"{app_name}.elf"
    map_file = APP_BUILD_DIR / f"{app_name}.map"

    # Remove stale output ELF before building so failures never leave old ELFs around
    if elf_out.exists():
        elf_out.unlink()

    ninja_lines = [
        "# Auto-generated by scripts/py/build_app.py",
        f"builddir = {ninja_escape(APP_BUILD_DIR)}",
        f"cc  = {ninja_escape(tools.gcc)}",
        f"cxx = {ninja_escape(tools.gxx)}",
        f"ld  = {ninja_escape(linker)}",
        f"cflags   = {common_flags} {extra_cflags}",
        f"cxxflags = {common_flags} -fno-exceptions -fno-rtti {extra_cxxflags}",
        f"asflags  = {common_flags} -x assembler-with-cpp",
        (
            f"ldflags  = -mcpu=cortex-a53 -march=armv8-a -Wl,--gc-sections "
            f'-Wl,-T -Wl,"{str(lscript).replace(chr(92), "/")}" '
            f'-Wl,-Map="{str(map_file).replace(chr(92), "/")}" '
            f'-L"{str(PLATFORM_DIR / "lib").replace(chr(92), "/")}" '
            f"{extra_ldflags}"
        ),
        f"libs     = {lib_group}",
        "",
        "rule cc",
        "  command = $cc $cflags -MF $out.d -c $in -o $out",
        "  depfile = $out.d",
        "  deps = gcc",
        "  description = CC $in",
        "",
        "rule cxx",
        "  command = $cxx $cxxflags -MF $out.d -c $in -o $out",
        "  depfile = $out.d",
        "  deps = gcc",
        "  description = CXX $in",
        "",
        "rule asm",
        "  command = $cc $asflags -MF $out.d -c $in -o $out",
        "  depfile = $out.d",
        "  deps = gcc",
        "  description = AS $in",
        "",
        "rule link",
        "  command = $ld $ldflags $in $libs -o $out",
        "  description = LINK $out",
        "",
    ]

    obj_paths: List[Path] = []
    obj_root = APP_BUILD_DIR / "obj"
    for src in sources:
        rel = src.relative_to(src_root)
        obj = obj_root / rel.with_suffix(rel.suffix + ".o")
        obj.parent.mkdir(parents=True, exist_ok=True)
        obj_paths.append(obj)

        if src.suffix in C_EXTS:
            rule = "cc"
        elif src.suffix in CXX_EXTS:
            rule = "cxx"
        else:
            rule = "asm"
        ninja_lines.append(f"build {ninja_escape(obj)}: {rule} {ninja_escape(src)}")

    objs_str = " ".join(ninja_escape(o) for o in obj_paths)
    ninja_lines.append("")
    ninja_lines.append(
        f"build {ninja_escape(elf_build)}: link {objs_str} | {ninja_escape(libxil)} {ninja_escape(lscript)}"
    )
    ninja_lines.append(f"default {ninja_escape(elf_build)}")

    ninja_file = APP_BUILD_DIR / "build.ninja"
    ninja_file.write_text("\n".join(ninja_lines) + "\n", encoding="utf-8")

    say(f"Building '{app_name}' ({build_mode.title()}, {len(sources)} source file(s))")
    cmd = [str(tools.ninja), "-f", str(ninja_file)]
    if args.verbose:
        cmd.append("-v")
    res = subprocess.run(cmd)
    if res.returncode != 0 or not elf_build.exists():
        die(f"Application build failed (see compiler/linker errors above)")

    shutil.copy2(elf_build, elf_out)
    say(f"OK: {elf_out}")
    subprocess.run([str(tools.size), str(elf_out)])


if __name__ == "__main__":
    main()
