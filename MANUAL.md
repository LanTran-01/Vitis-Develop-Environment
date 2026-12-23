# User Manual — Vitis-Free ZynqMP Cortex-A53 Build Environment

This manual explains how to set up, configure, run, and troubleshoot the standalone **Zynq UltraScale+ MPSoC (Cortex-A53 64-bit)** build environment on a Windows PC **without Vitis or Vivado installed**.

---

## 1. Requirements

- **OS:** Windows 10 or Windows 11 (64-bit)
- **Pre-installed tools:** **None required.** (`setup.bat` uses built-in Windows PowerShell, `curl.exe`, and `tar.exe`.)
- **Internet access:** Needed **once** when running `setup.bat` (~230 MB total download). After `setup.bat` completes, the entire directory works **100% offline** (you can even zip/copy the folder including `tools\` to an air-gapped PC).
- **Target hardware:** Zynq UltraScale+ MPSoC Cortex-A53 64-bit designs (such as the **Kria KV260**).
- **Input:** A Vivado-exported `.xsa` file (from Vivado: *File → Export → Export Hardware*).

---

## 2. Directory Structure

```text
Vitis-Develop-Environment\
├── setup.bat                # One-time setup: downloads portable tools into tools\
├── config\
│   └── project.cfg          # All build, platform, UART, and compiler settings
├── hw\                      # Put your Vivado .xsa file here
├── src\                     # Put your C / C++ / Header / Assembly files here
├── scripts\
│   ├── xsa_info.bat         # Inspect your .xsa (CPUs, memory, UARTs, IPs, IRQs)
│   ├── build_platform.bat   # Analyze .xsa, generate BSP, compile libxil.a
│   ├── build_app.bat        # Compile src\** and link -> build\out\<name>.elf
│   ├── clean.bat            # Delete build\ (keeps tools\, hw\, src\, config\)
│   └── py\                  # Internal Python parser & build engine
├── tools\                   # Auto-created by setup.bat (Python, Arm GCC, Ninja, EmbeddedSW)
└── build\                   # Auto-generated outputs (safe to delete anytime)
    ├── hw\                  # Extracted .xsa contents (.hwh, .bit, psu_init.*, etc.)
    ├── platform\            # Generated BSP: include\, src\, lib\libxil.a, lscript.ld
    ├── app\                 # Compiled app .o files, map file, Ninja build file
    └── out\                 # Final ELF binary: <name>.elf
```

---

## 3. Step-by-Step Quick Start

Open **PowerShell** (or **Command Prompt**) inside the repository root folder.

### Step 1 — One-Time Setup
```powershell
.\setup.bat
```
This downloads and unpacks four portable tools into `tools\`:
- Portable Python 3.11.9
- Ninja 1.12.1
- Arm GNU Toolchain 11.2 (`aarch64-none-elf-gcc` / `g++` / `ar` / `size`)
- Xilinx `embeddedsw` (`xilinx_v2022.2`)

You only need to run this once per PC. To re-download everything from scratch, run `.\setup.bat --force`.

### Step 2 — Add Your `.xsa` File & Inspect It
Copy your `.xsa` file exported from Vivado into the `hw\` folder, then run:
```powershell
.\scripts\xsa_info.bat
```
This prints:
- FPGA part and design name
- A53 CPU clock and timestamp clock frequencies
- Memory regions (DDR low, DDR high, OCM)
- Serial / debug IP candidates (e.g., `psu_uart_1`, `axi_uart16550_0`, `psu_coresight_0`)
- All enabled PS peripherals and PL AXI peripherals with base/high addresses
- All fabric interrupts traced to GIC SPI IDs (`XPAR_FABRIC_*_INTR`)

### Step 3 — Review `config\project.cfg`
Open `config\project.cfg` and adjust any settings you need (the defaults already match Kria KV260 with `psu_cortexa53_0` and automatic `psu_uart_1` console selection). See [Section 4](#4-configuration-reference-configprojectcfg) for every option.

### Step 4 — Generate the Platform & Build `libxil.a`
```powershell
.\scripts\build_platform.bat
```
This unpacks your `.xsa`, parses the `.hwh` XML, generates `xparameters.h`, `bspconfig.h`, `outbyte.c`/`inbyte.c`, driver config tables (`x*_g.c`), and `lscript.ld`, then compiles the entire BSP into `build\platform\lib\libxil.a` (~10–20 seconds).

### Step 5 — Paste Your Application Code & Build the `.elf`
Paste your application source files directly into `src\`. Nested subfolders (such as `src\app\main.c`, `src\drivers\sysmon.c`, `src\inc\config.h`) are supported automatically.

Then run:
```powershell
.\scripts\build_app.bat
```
When compilation succeeds, your `.elf` is written to:
```text
build\out\app.elf
```
(or `build\out\<name>.elf` matching `[app] name` in `config\project.cfg`), followed by a section size summary (`text`, `data`, `bss`).

---

## 4. Configuration Reference (`config\project.cfg`)

Lines starting with `#` or `;` are comments. Inline `#` comments are supported.

### `[platform]` Section

| Key | Default | Description |
|---|---|---|
| `name` | `hw_platform` | Logical platform name |
| `xsa` | `auto` | `auto` uses the single `.xsa` file in `hw\`. If you keep multiple `.xsa` files in `hw\`, specify one explicitly (e.g. `hw/kv260_top.xsa`) |
| `proc` | `psu_cortexa53_0` | Target Cortex-A53 core (`psu_cortexa53_0`..`3`) |
| `stdout` | `auto` | Console output peripheral for `xil_printf` / `printf`. `auto` picks `psu_uart_1` → `psu_uart_0` → `axi_uart16550` → `axi_uartlite` → `psu_coresight_0`. Set `none` to disable |
| `stdin` | `auto` | Console input peripheral for `inbyte` / `scanf`. Same options as `stdout` |
| `ddr_origin` | `auto` | Linker script DDR base address. `auto` uses the low DDR base from `.hwh` (typically `0x00000000`). Set a hex value (e.g. `0x10000000`) to relocate |
| `ddr_length` | `auto` | Linker script DDR length. `auto` uses low DDR size from `.hwh` (capped at `0x7FF00000` when starting at `0x0`) |
| `stack_size` | `0x2000` | EL3 stack size in bytes (default 8 KB) |
| `heap_size` | `0x2000` | Heap size in bytes for `malloc`/`new` (default 8 KB) |
| `bsp_cflags` | *(empty)* | Optional extra flags passed to GCC when compiling the BSP |

### `[app]` Section

| Key | Default | Description |
|---|---|---|
| `name` | `app` | Base filename of the output binary → `build\out\<name>.elf` |
| `src` | `src` | Root directory to recursively scan for application source files |
| `build` | `Debug` | `Debug` (`-O0 -g3`) or `Release` (`-O2 -DNDEBUG`) |
| `defines` | *(empty)* | Space-separated preprocessor macros (without `-D`), e.g. `MY_FLAG BAUD=115200` |
| `includes` | *(empty)* | Extra include folders outside `src\` (space-separated, relative to repo root) |
| `libs` | `m` | Extra libraries to link (space-separated, without `-l`, e.g. `m`) |
| `cflags` | *(empty)* | Extra C compiler flags |
| `cxxflags` | *(empty)* | Extra C++ compiler flags (note `-fno-exceptions -fno-rtti` are set by default) |
| `ldflags` | *(empty)* | Extra linker flags |

---

## 5. Script Command Reference

All `.bat` scripts can be run from either PowerShell (`.\scripts\...`) or `cmd` (`scripts\...`).

| Command | Action |
|---|---|
| `setup.bat` | Install portable tools into `tools\` (skips components already installed) |
| `setup.bat --force` | Force re-download and re-extraction of all portable tools |
| `scripts\xsa_info.bat` | Print hardware summary of the `.xsa` in `hw\` |
| `scripts\build_platform.bat` | Regenerate `build\platform\` from `.xsa` and compile `libxil.a` |
| `scripts\build_app.bat` | Incrementally compile `src\**` and link `build\out\<name>.elf` |
| `scripts\build_app.bat --clean` | Delete `build\app\` and perform a full clean recompile of the app |
| `scripts\build_app.bat -v` | Show the exact GCC/G++/linker command lines during build |
| `scripts\clean.bat` | Delete `build\` completely (keeps `tools\`, `hw\`, `src\`, `config\`) |

---

## 6. Working With Your Application Code (`src\`)

- **Drop files directly in `src\`:** All `.c`, `.cpp`, `.cc`, `.cxx`, `.S`, and `.s` files anywhere under `src\` are discovered automatically.
- **Automatic include paths:** `src\` and every subdirectory under `src\` (e.g. `src\app\`, `src\drivers\`, `src\include\`) are automatically added as `-I` include directories, along with `build\platform\include\`.
- **Mixed C and C++:** If any `.cpp`/`.cc`/`.cxx` files are present, the build automatically links with `aarch64-none-elf-g++` and `-lstdc++`, and executes global C++ constructors via `.init_array` during startup (`xil-crt0.S`).
- **Custom Linker Script:** By default, `build_app.bat` links with the auto-generated `build\platform\lscript.ld`. If you drop your own `lscript.ld` directly in `src\lscript.ld`, `build_app.bat` automatically detects and uses it instead.
- **Inspecting generated hardware macros:** Open `build\platform\include\xparameters.h` after running `build_platform.bat` to see every generated `XPAR_*` device ID, base address, clock frequency, and interrupt ID.

---

## 7. Supported Hardware Drivers & Interrupts

When `build_platform.bat` analyzes your `.hwh`, it activates drivers in three layers:

1. **Built-in ZynqMP PS & AXI drivers (verified config tables):**
   - **PS:** `scugic` (`psu_acpu_gic`), `uartps`, `sysmonpsu` (`psu_ams`), `gpiops`, `iicps`, `spips`, `qspipsu`, `ttcps` (all 3 channels per TTC), `wdtps`, `sdps`, `emacps`, `canps`, `rtcpsu`, `csudma`, `zdma` (`adma`/`gdma`), `ipipsu`, `coresightps_dcc`
   - **PL:** `uartns550` (`axi_uart16550`), `uartlite` (`axi_uartlite`), `gpio` (`axi_gpio`), `iic` (`axi_iic`), `tmrctr` (`axi_timer`)
2. **Automatic EmbeddedSW fallback (any other Xilinx IP):**
   - Scans `tools\embeddedsw\XilinxProcessorIPLib\drivers\*\data\*.mdd` and parses the matching driver's `.tcl` script to automatically emit `xparameters.h` macros, `x<drv>_g.c`, and compile the driver into `libxil.a` (e.g., `axidma`, `axicdma`, `axivdma`, `spi`, `bram`, `intc`, `sysmon`, `clk_wiz`, etc.).
3. **Custom PL IPs:**
   - Any custom IP block in your Vivado block design receives `XPAR_<INST>_BASEADDR`, `XPAR_<INST>_HIGHADDR`, `XPAR_<INST>_S00_AXI_BASEADDR`, `XPAR_<INST>_S_AXI_BASEADDR`, and `XPAR_FABRIC_<INST>_<PORT>_INTR` (if connected to `pl_ps_irq0` or `pl_ps_irq1`).

---

## 8. Everyday Workflows

| When you... | Run... |
|---|---|
| Edit `.c`/`.cpp`/`.h` files in `src\` | `.\scripts\build_app.bat` |
| Change `build` (Debug/Release), `defines`, `libs`, or compiler flags in `config\project.cfg` | `.\scripts\build_app.bat --clean` |
| Replace the `.xsa` in `hw\` or change `[platform]` settings in `config\project.cfg` | `.\scripts\build_platform.bat` then `.\scripts\build_app.bat` |
| Want a completely fresh build from scratch | `.\scripts\clean.bat`, then `.\scripts\build_platform.bat`, then `.\scripts\build_app.bat` |
| Move to an offline Windows PC | Copy the entire folder including `tools\` — no need to re-run `setup.bat` |

---

## 9. Troubleshooting

| Symptom / Error | Cause & Fix |
|---|---|
| `ERROR: Portable tools not installed yet. Run setup.bat first.` | Run `.\setup.bat` from the repository root while connected to the internet. |
| `ERROR: No .xsa file found in hw\` | Copy your Vivado-exported `.xsa` file into the `hw\` folder. |
| `ERROR: Multiple .xsa files in hw\` | Keep only one `.xsa` in `hw\`, or set `xsa = hw/<your_file>.xsa` in `config\project.cfg`. |
| `ERROR: Console IP '...' not found in .xsa` | Run `.\scripts\xsa_info.bat` to see available serial IPs, and set `stdout`/`stdin` to one of them (or `auto`). |
| `undefined reference to 'sin'` (or other math function) | Ensure `libs = m` is set under `[app]` in `config\project.cfg`. |
| Missing `XPAR_*` macro for a custom or uncommon Xilinx IP | Check `build\platform\include\xparameters.h` to see the exact macro name generated from your `.hwh` instance name. |
| App links, but you need a different memory layout / load address | Set `ddr_origin`, `ddr_length`, `stack_size`, `heap_size` in `config\project.cfg` and re-run `build_platform.bat`, **or** place a custom `lscript.ld` directly in `src\`. |
| Want to see exact GCC/linker flags being executed | Run `.\scripts\build_app.bat -v`. |
