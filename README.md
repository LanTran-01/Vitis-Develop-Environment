# Vitis-Develop-Environment (Standalone, No Vitis or Vivado Required)

Build bare-metal **Zynq UltraScale+ MPSoC (Cortex-A53 64-bit, e.g. Kria KV260)** `.elf` binaries directly from a Vivado `.xsa` file on any Windows PC—**without installing Vitis or Vivado** (~300 MB portable toolchain instead of 50+ GB).

## How It Works

1. **`setup.bat`** (run once) downloads four self-contained portable tools into `tools/`:
   - Portable Python 3.11 (embeddable)
   - Arm GNU Toolchain 11.2 (`aarch64-none-elf-gcc`, same GCC version as Vitis 2022.2)
   - Ninja build system
   - Open-source [`Xilinx/embeddedsw`](https://github.com/Xilinx/embeddedsw) (`xilinx_v2022.2`)
   Zero pre-installed tools required on Windows 10/11.
2. **`scripts\build_platform.bat`** unpacks your `.xsa` from `hw/`, parses the `.hwh` hardware handoff XML, generates a Vitis-2022.2-compatible standalone BSP (`xparameters.h`, driver `x*_g.c` config tables, `bspconfig.h`, `lscript.ld`), and compiles `build\platform\lib\libxil.a`.
3. **`scripts\build_app.bat`** recursively discovers all `.c`, `.cpp`, and `.S` files in `src/` (automatically adding every subfolder to `-I`), links against `libxil.a` and `lscript.ld`, and outputs `build\out\<app>.elf`.

## Quick Start

```powershell
# 1. One-time setup: downloads portable Python, Arm GCC, Ninja, and EmbeddedSW into tools\
.\setup.bat

# 2. Drop your Vivado .xsa file into hw\
#    (Optional) Inspect processors, memory map, serial IPs, peripherals, and fabric IRQs:
.\scripts\xsa_info.bat

# 3. Generate the standalone BSP & compile libxil.a -> build\platform\
.\scripts\build_platform.bat

# 4. Paste your C / C++ / Assembly files directly into src\ (nested subfolders supported)
#    and build -> build\out\app.elf
.\scripts\build_app.bat
```

## Folder Layout

| Path | Purpose | Who edits |
|---|---|---|
| `setup.bat` | One-time portable toolchain installer (`tools\`) | Run once |
| `config\project.cfg` | Target CPU, UART (`stdout`/`stdin`), build mode, defines, libs, linker settings | You |
| `hw\` | Place your Vivado `.xsa` file here | You |
| `src\` | Place your `.c`/`.cpp`/`.h`/`.S` files here (subfolders like `src\app\main.c` work automatically). Optional custom `src\lscript.ld` overrides the auto-generated linker script. | You |
| `scripts\` | `.bat` entry points + Python generator engine (`scripts\py\`) | — |
| `tools\` | Auto-downloaded portable toolchain (gitignored) | `setup.bat` |
| `build\` | Generated platform (`build\platform\`), app objects (`build\app\`), and output ELF (`build\out\`) | Scripts |

## Scripts

| Script | What it does |
|---|---|
| `setup.bat [--force]` | Download/verify portable Python, Arm GCC 11.2, Ninja, and EmbeddedSW 2022.2 into `tools\` |
| `scripts\xsa_info.bat` | Parse the `.xsa` in `hw\` and print CPUs, DDR/OCM map, UARTs, PS/PL peripherals, and GIC fabric IRQs |
| `scripts\build_platform.bat` | Unpack `.xsa`, generate `xparameters.h`, `x*_g.c`, `lscript.ld`, and build `build\platform\lib\libxil.a` |
| `scripts\build_app.bat [--clean] [-v]` | Compile all sources under `src\` and produce `build\out\<app>.elf` with size report |
| `scripts\clean.bat` | Delete `build\` (keeps `tools\`, `hw\`, `src\`, `config\`) |

## Typical Workflows

- **You edited code in `src\`** → run `.\scripts\build_app.bat` (incremental Ninja build; only changed files recompile).
- **You changed `defines`, `cflags`, `libs`, or `build` mode in `config\project.cfg`** → run `.\scripts\build_app.bat --clean`.
- **You exported a new `.xsa` from Vivado or changed `[platform]` settings** → replace the `.xsa` in `hw\`, then run `.\scripts\build_platform.bat` and `.\scripts\build_app.bat`.
- **Custom linker script** → drop `lscript.ld` directly in `src\`; `build_app.bat` automatically uses it instead of `build\platform\lscript.ld`.
