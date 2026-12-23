# Antigravity Build Log & Architecture Summary (`antigravity.md`)

This document records the redesign and implementation carried out by Antigravity to convert `Vitis-Develop-Environment` into a **standalone, Vitis-free and Vivado-free** build environment that analyzes a Vivado `.xsa` file, generates a Vitis-2022.2-compatible Cortex-A53 64-bit standalone platform (`libxil.a`, `xparameters.h`, `x*_g.c`, `lscript.ld`), and compiles user application code into an `.elf` binary on a clean Windows PC.

---

## 1. Goal & Design Decisions

The original repository wrapped Vitis 2022.2 (`xsct`, `bootgen`, `program_flash`) via `.sh`/`.bat` and Tcl scripts, requiring a full 50+ GB Vitis installation.

Following an interactive design review (`/grill-me`), the following architecture and scope were locked in:

| Area | Decision |
|---|---|
| **Target Hardware** | Zynq UltraScale+ MPSoC — **Cortex-A53 64-bit** (`psu_cortexa53_0..3`, e.g. Kria KV260 / ZU+) |
| **OS & Driver API** | Standalone bare-metal only, **Vitis 2022.2 Classic APIs** (`xparameters.h`, `XPAR_*_DEVICE_ID`, `x*_g.c`, `xil_printf`, Xilinx drivers) |
| **Host OS & Setup** | Windows 10/11 with **zero pre-installed tools** (no Vitis, Vivado, Python, CMake, or Make). A one-time `setup.bat` downloads portable tools into `tools\` |
| **Source Discovery** | Paste application files directly into `src\` (supports nested subfolders such as `src\app\main.c`), auto-adds all subfolders to `-I`, compiles C (`.c`), C++ (`.cpp/.cc/.cxx`), and Assembly (`.S/.s`) |
| **Driver Generation** | 3-layer `.hwh` → BSP generator: Layer 1 verified emitters for ZynqMP PS & AXI drivers, Layer 2 automatic `.mdd`/`.tcl` fallback for other EmbeddedSW drivers, Layer 3 generic base/high/IRQ macros for custom PL IPs |
| **Linker Script** | Auto-generated `build\platform\lscript.ld` from `.hwh` DDR/OCM memory map (configurable in `config\project.cfg`), automatically overridden if `src\lscript.ld` exists |
| **Build Output** | Application `.elf` only (`build\out\<name>.elf`) |
| **Repository Strategy** | Replace the Vitis-dependent scripts directly inside `Vitis-Develop-Environment` (legacy XSCT scripts remain preserved in git history) |

---

## 2. How the Vitis-Free Pipeline Works

```text
hw\*.xsa (ZIP archive from Vivado)
   │
   ▼  scripts\build_platform.bat  (scripts/py/bsp_gen.py + hwh_parser.py)
build\hw\*.hwh (XML hardware handoff)
   ├─ Parses PS clocks, DDR/OCM regions, enabled PS peripherals, PL AXI slaves
   ├─ Traces pl_ps_irq0 / pl_ps_irq1 backward through xlconcat / xlslice -> GIC SPI IDs
   ├─ Copies ZynqMP A53-64 GCC standalone BSP from tools\embeddedsw\
   ├─ Generates build\platform\include\{xparameters.h, bspconfig.h}
   ├─ Generates build\platform\src\standalone\{outbyte.c, inbyte.c}
   ├─ Generates build\platform\src\drivers\<drv>\x<drv>_g.c for active drivers
   ├─ Generates build\platform\lscript.ld
   └─ Compiles everything in parallel via Ninja + aarch64-none-elf-gcc -> build\platform\lib\libxil.a
   │
   ▼  scripts\build_app.bat  (scripts/py/build_app.py)
src\**  (.c, .cpp, .cc, .cxx, .S, .s + all subfolders added to -I)
   ├─ Compiles incrementally via Ninja + aarch64-none-elf-gcc / g++
   ├─ Links against build\platform\lib\libxil.a + lscript.ld (-Wl,--gc-sections)
   └─ Copies output to build\out\<app>.elf and prints section sizes (aarch64-none-elf-size)
```

---

## 3. Portable Toolchain Installed by `setup.bat`

Checking the host machine showed that `python`, `cmake`, and `ninja` were not pre-installed, while Windows built-in `curl.exe`, `tar.exe`, and PowerShell 5.1 were available. Therefore, `setup.bat` (`scripts/setup.ps1`) uses only built-in Windows utilities to install four self-contained portable components into `tools\` (gitignored):

| Folder | Component | Version / Source |
|---|---|---|
| `tools\python\` | Python Embeddable (amd64) | `3.11.9` (`python.org`) — `python311._pth` updated to resolve `..\..\scripts\py` |
| `tools\ninja\` | Ninja Build | `1.12.1` (`ninja-build/ninja`) |
| `tools\arm-gnu-toolchain\` | Arm GNU Toolchain (`aarch64-none-elf`) | `11.2-2022.02` (exact GCC 11.2 match for Vitis 2022.2) |
| `tools\embeddedsw\` | AMD/Xilinx EmbeddedSW | Tag `xilinx_v2022.2` (`github.com/Xilinx/embeddedsw`) |

---

## 4. Inventory of Changes

### Added Files
- `setup.bat` — Entry point for one-time portable toolchain setup.
- `scripts\setup.ps1` — Downloads, extracts, normalizes, and verifies all four portable tools into `tools\`.
- `scripts\py\common.py` — Repo/tool path resolution, INI config parser (`config\project.cfg`), XSA lookup/ZIP extraction, frequency/integer parsing, Ninja escaping.
- `scripts\py\hwh_parser.py` — Vivado `.hwh` XML parser for ZynqMP: CPU/timestamp clocks, DDR4/OCM memory map (with `.bda` and `PSU__DDRC__*` support), 32+ ZynqMP PS peripherals, PL AXI slaves, and recursive fabric interrupt tracing (`pl_ps_irq0` → GIC 121–128, `pl_ps_irq1` → GIC 136–143).
- `scripts\py\xsa_info.py` — Human-readable hardware summary inspector (CPUs, memory map, serial/debug IPs, enabled PS & PL peripherals, fabric IRQs).
- `scripts\py\bsp_gen.py` — Complete standalone A53-64 BSP generator & Ninja builder (`xparameters.h`, `bspconfig.h`, `outbyte.c`/`inbyte.c`, Layer 1 + Layer 2 driver config tables, Layer 3 custom PL IP macros, `lscript.ld`, `libxil.a`).
- `scripts\py\build_app.py` — Recursive C/C++/Asm discovery in `src\`, automatic `-I` subfolder flags, `src\lscript.ld` override detection, incremental Ninja build, `.elf` output and `aarch64-none-elf-size` reporting.
- `antigravity.md` — This implementation record.
- `MANUAL.md` — Full end-user operating, configuration, and troubleshooting manual.

### Modified Files
- `config\project.cfg` — Replaced Zynq-7000/XSCT config with clean `[platform]` and `[app]` sections for standalone ZynqMP Cortex-A53 64-bit builds.
- `scripts\common.bat` — Replaced Vitis `settings64.bat` loader with portable `tools\python\python.exe` locator.
- `scripts\xsa_info.bat`, `scripts\build_platform.bat`, `scripts\build_app.bat`, `scripts\clean.bat` — Rewritten to invoke the portable Python scripts cleanly.
- `.gitignore` — Added `tools/`, `__pycache__/`, `*.pyc`, `*.log`.
- `.gitattributes` — Updated line-ending rules for `.py`, `.ps1`, `.bat`, `.cfg`, `.md`, `.xsa`.
- `README.md` — Rewritten for the Vitis-free workflow.

### Removed Legacy Files
- `config\vitis.env`
- `scripts\tcl\*` (`build_app.tcl`, `build_platform.tcl`, `common.tcl`, `debug.tcl`, `flash.tcl`, `jtag_uart.tcl`, `make_boot.tcl`, `term.tcl`, `uart.tcl`, `xsa_info.tcl`)
- `scripts\*.sh` (Linux XSCT wrappers)
- Vitis-dependent Windows wrappers: `scripts\debug.bat`, `scripts\flash.bat`, `scripts\jtag_uart.bat`, `scripts\make_boot.bat`, `scripts\uart.bat`, `scripts\xsct_shell.bat`

---

## 5. Issues Caught & Fixed During Implementation

1. **EmbeddedSW `boot.S` path in `setup.ps1`**: The initial verification check looked for `lib\bsp\standalone\src\arm\ARMv8\64bit\boot.S`, whereas EmbeddedSW `xilinx_v2022.2` places it at `lib\bsp\standalone\src\arm\ARMv8\64bit\gcc\boot.S`. Fixed and re-verified `setup.bat` exit code `0`.
2. **Duplicate `XPAR_SCUGIC_SINGLE_DEVICE_ID` warning**: `xparameters_ps.h` (included at the top of `xparameters.h`) already defines `XPAR_SCUGIC_SINGLE_DEVICE_ID 0U`. Removed the redundant `#define` in `bsp_gen.py`'s `_emit_scugic` so all 165 BSP translation units compile with zero warnings.
3. **Stray `.ninja_deps` / `.ninja_log` in repo root**: Added `builddir = ...` to the generated `build\platform\build.ninja` and `build\app\build.ninja` files so Ninja keeps all build metadata strictly inside `build\`.

---

## 6. End-to-End Verification Results

1. **Portable Tool Installation (`.\setup.bat`)**:
   - Verified on Windows with no pre-installed Python/CMake/Ninja/Vitis:
     - `Python 3.11.9`
     - `Ninja 1.12.1`
     - `aarch64-none-elf-gcc.exe (GNU Toolchain for the Arm Architecture 11.2-2022.02 (arm-11.14)) 11.2.1 20220111`
     - `Xilinx/embeddedsw` (`xilinx_v2022.2`)
2. **Synthetic Kria KV260 `.xsa` + Nested C/C++ App Test**:
   - Created a synthetic KV260 `.xsa` containing `zynq_ultra_ps_e_0` (DDR4, `psu_uart_1`, `psu_i2c_1`, `psu_spi_0`, `psu_gpio_0`, `psu_qspi_0`, `psu_sd_1`, `psu_ethernet_3`, `psu_ttc_0/1`, `psu_wdt_0`, `psu_ams`, `psu_acpu_gic`, `psu_rtc`, `psu_ipi_0`, `psu_csudma`, `psu_adma_0..7`, `psu_gdma_0..7`), PL IPs (`axi_uart16550_0/1`, `axi_gpio_0`, `axi_timer_0`, `axi_dma_0`, `my_custom_ip_0`), and an `xlconcat_0` block driving `pl_ps_irq0`.
   - Created a multi-directory C + C++ test application (`src\app\main.c`, `src\drivers\sysmon.c`, `src\drivers\sysmon.h`, `src\util\helper.cpp`, `src\util\helper.hpp`) exercising `xil_printf`, `XUartPs`, `XUartNs550`, `XSysMonPsu`, `XScuGic`, `XGpio`, `XAxiDma` (Layer 2 auto-TCL driver), custom IP register/IRQ macros, `sleep`, C++ global constructors, and `-lm`.
   - **Results**:
     - `.\scripts\xsa_info.bat`: Parsed all 32 PS peripherals, 6 PL peripherals, DDR/OCM map, and traced all 4 fabric IRQs (`121..124`).
     - `.\scripts\build_platform.bat`: Generated platform and compiled 165 object files across 20 active drivers + standalone BSP into `build\platform\lib\libxil.a` in ~15 seconds with zero warnings and zero errors.
     - `.\scripts\build_app.bat` and `--clean`: Compiled all C/C++ sources and linked `build\out\app.elf` (`text=43444, data=5320, bss=23800`).
     - `aarch64-none-elf-readelf` & `nm`: Confirmed valid `ELF64` `AArch64` `EXEC`, entry point `0x0` (`_vector_table`), 4 KB-aligned `.mmu_tbl0/1/2`, populated `.init_array`, `.heap`, `.stack`, and all expected driver/application symbols.
     - `.\scripts\clean.bat`: Cleanly removed `build\` while preserving `tools\`.
   - Removed the temporary synthetic test fixture from `hw\` and `src\` so the repository is clean and ready for real hardware files.
