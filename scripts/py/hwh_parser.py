"""Vivado .hwh XML parser for Zynq UltraScale+ MPSoC (Cortex-A53 64-bit).

Extracts:
  - ZynqMP PS configuration (clocks, DDR memory map, enabled PS peripherals)
  - All PL AXI slave peripherals (base/high address, parameters, VLNV/MODTYPE)
  - Fabric interrupt connections traced back from pl_ps_irq0/pl_ps_irq1 through
    xlconcat / xlslice / inverter blocks to exact GIC SPI interrupt IDs
  - Available processors and serial/debug IPs
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from common import parse_freq_hz, parse_int


# Standard ZynqMP PS peripheral hardware table:
# (instance_name, modtype, baseaddr, highaddr, enable_param, freq_params, gic_irqs)
# Note: GIC SPI IDs here match Xilinx xparameters_ps.h (XPS_*_INT_ID = SPI + 32).
ZYNQMP_PS_PERIPHERALS = [
    # UARTs
    ("psu_uart_0", "psu_uart", 0xFF000000, 0xFF000FFF,
     ["PSU__UART0__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__UART0_REF_CTRL__ACT_FREQMHZ", "PSU__UART0__PERIPHERAL__FREQMHZ"],
     [53]),
    ("psu_uart_1", "psu_uart", 0xFF010000, 0xFF010FFF,
     ["PSU__UART1__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__UART1_REF_CTRL__ACT_FREQMHZ", "PSU__UART1__PERIPHERAL__FREQMHZ"],
     [54]),
    # I2C
    ("psu_i2c_0", "psu_i2c", 0xFF020000, 0xFF020FFF,
     ["PSU__I2C0__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__I2C0_REF_CTRL__ACT_FREQMHZ", "PSU__I2C0__PERIPHERAL__FREQMHZ"],
     [49]),
    ("psu_i2c_1", "psu_i2c", 0xFF030000, 0xFF030FFF,
     ["PSU__I2C1__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__I2C1_REF_CTRL__ACT_FREQMHZ", "PSU__I2C1__PERIPHERAL__FREQMHZ"],
     [50]),
    # SPI
    ("psu_spi_0", "psu_spi", 0xFF040000, 0xFF040FFF,
     ["PSU__SPI0__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__SPI0_REF_CTRL__ACT_FREQMHZ", "PSU__SPI0__PERIPHERAL__FREQMHZ"],
     [51]),
    ("psu_spi_1", "psu_spi", 0xFF050000, 0xFF050FFF,
     ["PSU__SPI1__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__SPI1_REF_CTRL__ACT_FREQMHZ", "PSU__SPI1__PERIPHERAL__FREQMHZ"],
     [52]),
    # CAN
    ("psu_can_0", "psu_can", 0xFF060000, 0xFF060FFF,
     ["PSU__CAN0__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__CAN0_REF_CTRL__ACT_FREQMHZ", "PSU__CAN0__PERIPHERAL__FREQMHZ"],
     [55]),
    ("psu_can_1", "psu_can", 0xFF070000, 0xFF070FFF,
     ["PSU__CAN1__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__CAN1_REF_CTRL__ACT_FREQMHZ", "PSU__CAN1__PERIPHERAL__FREQMHZ"],
     [56]),
    # GPIO
    ("psu_gpio_0", "psu_gpio", 0xFF0A0000, 0xFF0A0FFF,
     ["PSU__GPIO0_MIO__PERIPHERAL__ENABLE", "PSU__GPIO1_MIO__PERIPHERAL__ENABLE",
      "PSU__GPIO2_MIO__PERIPHERAL__ENABLE", "PSU__GPIO_EMIO__PERIPHERAL__ENABLE"],
     [],
     [48]),
    # Ethernet GEM
    ("psu_ethernet_0", "psu_ethernet", 0xFF0B0000, 0xFF0B0FFF,
     ["PSU__ENET0__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__GEM0_REF_CTRL__ACT_FREQMHZ"],
     [89]),
    ("psu_ethernet_1", "psu_ethernet", 0xFF0C0000, 0xFF0C0FFF,
     ["PSU__ENET1__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__GEM1_REF_CTRL__ACT_FREQMHZ"],
     [91]),
    ("psu_ethernet_2", "psu_ethernet", 0xFF0D0000, 0xFF0D0FFF,
     ["PSU__ENET2__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__GEM2_REF_CTRL__ACT_FREQMHZ"],
     [93]),
    ("psu_ethernet_3", "psu_ethernet", 0xFF0E0000, 0xFF0E0FFF,
     ["PSU__ENET3__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__GEM3_REF_CTRL__ACT_FREQMHZ"],
     [95]),
    # QSPI
    ("psu_qspi_0", "psu_qspi", 0xFF0F0000, 0xFF0FFFFF,
     ["PSU__QSPI__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__QSPI_REF_CTRL__ACT_FREQMHZ", "PSU__QSPI__PERIPHERAL__FREQMHZ"],
     [47]),
    # TTC (each TTC has 3 timer channels = 3 instances in Vitis!)
    ("psu_ttc_0", "psu_ttc", 0xFF110000, 0xFF110FFF,
     ["PSU__TTC0__PERIPHERAL__ENABLE"],
     ["PSU__TTC0__WAVEOUT__PERIPHERAL__FREQMHZ", "PSU__CRL_APB__LPD_LSBUS_CTRL__ACT_FREQMHZ"],
     [68, 69, 70]),
    ("psu_ttc_1", "psu_ttc", 0xFF120000, 0xFF120FFF,
     ["PSU__TTC1__PERIPHERAL__ENABLE"],
     ["PSU__TTC1__WAVEOUT__PERIPHERAL__FREQMHZ", "PSU__CRL_APB__LPD_LSBUS_CTRL__ACT_FREQMHZ"],
     [71, 72, 73]),
    ("psu_ttc_2", "psu_ttc", 0xFF130000, 0xFF130FFF,
     ["PSU__TTC2__PERIPHERAL__ENABLE"],
     ["PSU__TTC2__WAVEOUT__PERIPHERAL__FREQMHZ", "PSU__CRL_APB__LPD_LSBUS_CTRL__ACT_FREQMHZ"],
     [74, 75, 76]),
    ("psu_ttc_3", "psu_ttc", 0xFF140000, 0xFF140FFF,
     ["PSU__TTC3__PERIPHERAL__ENABLE"],
     ["PSU__TTC3__WAVEOUT__PERIPHERAL__FREQMHZ", "PSU__CRL_APB__LPD_LSBUS_CTRL__ACT_FREQMHZ"],
     [77, 78, 79]),
    # Watchdogs
    ("psu_wdt_0", "psu_wdt", 0xFF150000, 0xFF150FFF,
     ["PSU__SWDT0__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__LPD_WDT_CTRL__ACT_FREQMHZ", "PSU__CRL_APB__LPD_LSBUS_CTRL__ACT_FREQMHZ"],
     [84]),
    ("psu_wdt_1", "psu_wdt", 0xFD4D0000, 0xFD4D0FFF,
     ["PSU__SWDT1__PERIPHERAL__ENABLE"],
     ["PSU__CRF_APB__TOPSW_LSBUS_CTRL__ACT_FREQMHZ"],
     [145]),
    # SD
    ("psu_sd_0", "psu_sd", 0xFF160000, 0xFF160FFF,
     ["PSU__SD0__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__SDIO0_REF_CTRL__ACT_FREQMHZ"],
     [80]),
    ("psu_sd_1", "psu_sd", 0xFF170000, 0xFF170FFF,
     ["PSU__SD1__PERIPHERAL__ENABLE"],
     ["PSU__CRL_APB__SDIO1_REF_CTRL__ACT_FREQMHZ"],
     [81]),
    # Always-present ZynqMP PS blocks
    ("psu_acpu_gic", "psu_acpu_gic", 0xF9010000, 0xF902FFFF, None, [], []),
    ("psu_ams", "psu_ams", 0xFFA50000, 0xFFA50FFF, None,
     ["PSU__CRL_APB__AMS_REF_CTRL__ACT_FREQMHZ"], [88]),
    ("psu_rtc", "psu_rtc", 0xFFA60000, 0xFFA60FFF, None, [], [58, 59]),
    ("psu_ipi_0", "psu_ipi", 0xFF300000, 0xFF300FFF, None, [], [67]),
    ("psu_csudma", "psu_csudma", 0xFFC80000, 0xFFC8FFFF, None, [], [118]),
    ("psu_coresight_0", "psu_coresight_comp", 0xFE800000, 0xFE80FFFF, None, [], []),
    # LPD ADMA (0..7)
    ("psu_adma_0", "psu_adma", 0xFFA80000, 0xFFA8FFFF, None, [], [109]),
    ("psu_adma_1", "psu_adma", 0xFFA90000, 0xFFA9FFFF, None, [], [110]),
    ("psu_adma_2", "psu_adma", 0xFFAA0000, 0xFFAAFFFF, None, [], [111]),
    ("psu_adma_3", "psu_adma", 0xFFAB0000, 0xFFABFFFF, None, [], [112]),
    ("psu_adma_4", "psu_adma", 0xFFAC0000, 0xFFACFFFF, None, [], [113]),
    ("psu_adma_5", "psu_adma", 0xFFAD0000, 0xFFADFFFF, None, [], [114]),
    ("psu_adma_6", "psu_adma", 0xFFAE0000, 0xFFAEFFFF, None, [], [115]),
    ("psu_adma_7", "psu_adma", 0xFFAF0000, 0xFFAFFFFF, None, [], [116]),
    # FPD GDMA (0..7)
    ("psu_gdma_0", "psu_gdma", 0xFD500000, 0xFD50FFFF, None, [], [156]),
    ("psu_gdma_1", "psu_gdma", 0xFD510000, 0xFD51FFFF, None, [], [157]),
    ("psu_gdma_2", "psu_gdma", 0xFD520000, 0xFD52FFFF, None, [], [158]),
    ("psu_gdma_3", "psu_gdma", 0xFD530000, 0xFD53FFFF, None, [], [159]),
    ("psu_gdma_4", "psu_gdma", 0xFD540000, 0xFD54FFFF, None, [], [160]),
    ("psu_gdma_5", "psu_gdma", 0xFD550000, 0xFD55FFFF, None, [], [161]),
    ("psu_gdma_6", "psu_gdma", 0xFD560000, 0xFD56FFFF, None, [], [162]),
    ("psu_gdma_7", "psu_gdma", 0xFD570000, 0xFD57FFFF, None, [], [163]),
]


@dataclass
class MemoryRegion:
    name: str
    baseaddr: int
    highaddr: int
    mem_type: str = "MEMORY"  # MEMORY or REGISTER

    @property
    def size(self) -> int:
        return (self.highaddr - self.baseaddr + 1) if self.highaddr >= self.baseaddr else 0


@dataclass
class Peripheral:
    instance: str
    modtype: str
    vlnv: str = ""
    baseaddr: int = 0
    highaddr: int = 0
    is_ps: bool = False
    params: Dict[str, str] = field(default_factory=dict)
    irqs: Dict[str, int] = field(default_factory=dict)  # port_name -> GIC IRQ ID
    clk_freq_hz: int = 0


@dataclass
class HardwareDesign:
    hwh_path: Path
    part: str = ""
    design_name: str = ""
    ps_instance: str = ""
    ps_params: Dict[str, str] = field(default_factory=dict)
    processors: List[str] = field(default_factory=list)
    cpu_freq_hz: int = 1_333_333_333
    timestamp_freq_hz: int = 99_999_999
    memories: List[MemoryRegion] = field(default_factory=list)
    peripherals: List[Peripheral] = field(default_factory=list)
    fabric_irqs: List[Tuple[str, str, int]] = field(default_factory=list)  # (inst, port, gic_id)

    def get_peripheral(self, instance: str) -> Optional[Peripheral]:
        for p in self.peripherals:
            if p.instance == instance:
                return p
        return None

    def get_by_modtype(self, *modtypes: str) -> List[Peripheral]:
        wanted = {m.lower() for m in modtypes}
        return [p for p in self.peripherals if p.modtype.lower() in wanted]

    def serial_ips(self) -> List[Peripheral]:
        out = []
        for p in self.peripherals:
            mt = p.modtype.lower()
            if "uart" in mt or "coresight" in mt:
                out.append(p)
        return out


def _clean_instance_name(name: str) -> str:
    """Flatten hierarchical BD instance names like /subsys/axi_uart_0 -> subsys_axi_uart_0."""
    return name.strip("/").replace("/", "_")


def _parse_ddr_regions(ps_params: Dict[str, str], memranges: List[MemoryRegion],
                       hw_dir: Optional[Path]) -> List[MemoryRegion]:
    """Determine DDR low/high and OCM memory regions from .hwh, .bda, and PS params."""
    regions: List[MemoryRegion] = []

    # 1. Check explicit MEMRANGEs from .hwh first (if Vivado wrote PSU_DDR_0 etc.)
    for mr in memranges:
        nm = mr.name.lower()
        if "ddr" in nm or "ocm" in nm:
            regions.append(mr)

    # 2. Also check .bda (Block Design Address JSON) if present next to .hwh
    if not any("ddr" in r.name.lower() for r in regions) and hw_dir is not None:
        for bda in sorted(hw_dir.rglob("*.bda")):
            try:
                data = json.loads(bda.read_text(encoding="utf-8", errors="ignore"))
                # Walk any dict containing base_addr / range
                stack = [data]
                while stack:
                    cur = stack.pop()
                    if isinstance(cur, dict):
                        val_str = str(cur.get("value", "") or cur.get("SI", "") or cur.get("MI", ""))
                        if "base_addr" in cur and "range" in cur:
                            base = parse_int(str(cur["base_addr"]))
                            size = parse_int(str(cur["range"]))
                            name = str(cur.get("name", "") or cur.get("slave_segment", ""))
                            if size > 0 and "ddr" in name.lower():
                                regions.append(MemoryRegion(name, base, base + size - 1, "MEMORY"))
                        for v in cur.values():
                            if isinstance(v, (dict, list)):
                                stack.append(v)
                    elif isinstance(cur, list):
                        stack.extend(cur)
            except Exception:
                pass

    # 3. Compute DDR size from ZynqMP DDRC parameters if not explicitly in MEMRANGE
    if not any("ddr" in r.name.lower() for r in regions):
        ddrc_en = ps_params.get("PSU__DDRC__ENABLE", "1")
        if ddrc_en != "0":
            # Compute total DDR bytes from DDRC geometry if available
            total_bytes = _estimate_ddrc_size_bytes(ps_params)
            # Low DDR window on ZynqMP is 0x00000000 .. 0x7FFFFFFF (max 2 GB)
            low_size = min(total_bytes, 0x80000000)
            regions.append(MemoryRegion("psu_ddr_0", 0x00000000, low_size - 1, "MEMORY"))
            if total_bytes > 0x80000000 and ps_params.get("PSU__DDR_HIGH_ADDRESS_GUI_ENABLE", "1") != "0":
                high_size = total_bytes - 0x80000000
                regions.append(MemoryRegion("psu_ddr_1", 0x800000000, 0x800000000 + high_size - 1, "MEMORY"))

    # Always ensure OCM RAM is listed
    if not any("ocm" in r.name.lower() for r in regions):
        regions.append(MemoryRegion("psu_ocm_ram_0", 0xFFFC0000, 0xFFFFFFFF, "MEMORY"))

    # Deduplicate by (baseaddr, highaddr)
    seen = set()
    unique: List[MemoryRegion] = []
    for r in regions:
        key = (r.baseaddr, r.highaddr)
        if key not in seen and r.size > 0:
            seen.add(key)
            unique.append(r)
    unique.sort(key=lambda r: r.baseaddr)
    return unique


def _estimate_ddrc_size_bytes(ps_params: Dict[str, str]) -> int:
    """Calculate ZynqMP DDR size from Vivado PSU__DDRC__* parameters (default 4 GB on KV260 / 2 GB fallback)."""
    # Explicit high/low address params if present
    low_high = parse_int(ps_params.get("PSU__DDR_LOW_HIGHADDR", ""))
    if low_high > 0:
        return low_high + 1

    # Standard DDR4/DDR3 geometry calculation:
    # bytes = (bus_width_bits / 8) * (2^row) * (2^col) * (2^bank) * (2^bg) * ranks
    bus_w_str = ps_params.get("PSU__DDRC__BUS_WIDTH", "")
    bus_bits = 64
    if "32" in bus_w_str:
        bus_bits = 32
    elif "16" in bus_w_str:
        bus_bits = 16

    row = parse_int(ps_params.get("PSU__DDRC__ROW_ADDR_COUNT", ""), 0)
    col = parse_int(ps_params.get("PSU__DDRC__COL_ADDR_COUNT", ""), 0)
    bank = parse_int(ps_params.get("PSU__DDRC__BANK_ADDR_COUNT", ""), 0)
    bg = parse_int(ps_params.get("PSU__DDRC__BG_ADDR_COUNT", ""), 0)
    ranks = parse_int(ps_params.get("PSU__DDRC__RANK_ADDR_COUNT", ""), 0)

    if row > 0 and col > 0:
        # Also check DRAM device capacity if explicit
        cap_mb_str = ps_params.get("PSU__DDRC__DEVICE_CAPACITY", "")
        m_cap = re.search(r"(\d+)\s*MBits", cap_mb_str, re.IGNORECASE)
        dev_w_str = ps_params.get("PSU__DDRC__DRAM_WIDTH", "")
        m_dw = re.search(r"(\d+)", dev_w_str)
        if m_cap and m_dw:
            cap_mbits = int(m_cap.group(1))
            dev_w = int(m_dw.group(1))
            if dev_w > 0:
                num_chips = max(1, bus_bits // dev_w)
                total = (cap_mbits * 1024 * 1024 // 8) * num_chips * (1 << ranks)
                if total >= 64 * 1024 * 1024:
                    return total
        total = (bus_bits // 8) * (1 << (row + col + bank + bg + ranks))
        if total >= 64 * 1024 * 1024:
            return total

    # Safe ZynqMP default (2 GB low DDR window; Kria KV260 has 4 GB total = 2 GB low + 2 GB high)
    return 0x80000000


def _trace_fabric_irqs(
    modules: Dict[str, ET.Element],
    ps_elem: ET.Element,
) -> List[Tuple[str, str, int]]:
    """Trace pl_ps_irq0[7:0] (GIC 121..128) and pl_ps_irq1[7:0] (GIC 136..143) back to source IP ports."""
    # Map signal_name -> list of (module_inst, port_name, port_elem) that DRIVE that signal (DIR="O" or "IO")
    drivers: Dict[str, List[Tuple[str, str, ET.Element]]] = {}
    mod_ports: Dict[str, Dict[str, ET.Element]] = {}
    mod_params: Dict[str, Dict[str, str]] = {}

    for inst, elem in modules.items():
        ports_map: Dict[str, ET.Element] = {}
        for p in elem.findall("./PORTS/PORT"):
            pname = p.get("NAME", "")
            ports_map[pname] = p
            pdir = p.get("DIR", "").upper()
            sig = p.get("SIGNAME", "")
            if sig and pdir in ("O", "IO"):
                drivers.setdefault(sig, []).append((inst, pname, p))
        mod_ports[inst] = ports_map
        mod_params[inst] = {
            pr.get("NAME", ""): pr.get("VALUE", "")
            for pr in elem.findall("./PARAMETERS/PARAMETER")
        }

    def trace_signal(sig: str, bit_offset: int, visited: set) -> List[Tuple[str, str, int]]:
        """Return list of (src_inst, src_port, relative_bit) driving `sig` starting at `bit_offset`."""
        if not sig or sig in visited:
            return []
        visited = visited | {sig}
        results: List[Tuple[str, str, int]] = []
        for inst, pname, _ in drivers.get(sig, []):
            elem = modules[inst]
            mt = elem.get("MODTYPE", "").lower()
            params = mod_params[inst]

            if mt == "xlconcat":
                num_ports = parse_int(params.get("NUM_PORTS", "2"), 2)
                cur_bit = bit_offset
                for idx in range(num_ports):
                    in_name = f"In{idx}"
                    w = parse_int(params.get(f"IN{idx}_WIDTH", "1"), 1)
                    in_port = mod_ports[inst].get(in_name)
                    if in_port is not None:
                        in_sig = in_port.get("SIGNAME", "")
                        if in_sig:
                            results.extend(trace_signal(in_sig, cur_bit, visited))
                    cur_bit += w
            elif mt == "xlslice":
                in_port = mod_ports[inst].get("Din")
                if in_port is not None and in_port.get("SIGNAME"):
                    results.extend(trace_signal(in_port.get("SIGNAME", ""), bit_offset, visited))
            elif mt in ("util_vector_logic", "xlconstant"):
                if mt == "util_vector_logic":
                    in_port = mod_ports[inst].get("Op1")
                    if in_port is not None and in_port.get("SIGNAME"):
                        results.extend(trace_signal(in_port.get("SIGNAME", ""), bit_offset, visited))
            else:
                results.append((_clean_instance_name(inst), pname, bit_offset))
        return results

    found: List[Tuple[str, str, int]] = []
    ps_ports = {p.get("NAME", ""): p for p in ps_elem.findall("./PORTS/PORT")}

    # pl_ps_irq0 -> GIC SPI 121..128; pl_ps_irq1 -> GIC SPI 136..143
    for irq_port_name, base_gic_id in [("pl_ps_irq0", 121), ("pl_ps_irq1", 136)]:
        port = ps_ports.get(irq_port_name)
        if port is None:
            continue
        sig = port.get("SIGNAME", "")
        if not sig:
            continue
        for src_inst, src_port, bit in trace_signal(sig, 0, set()):
            if 0 <= bit < 8:
                found.append((src_inst, src_port, base_gic_id + bit))

    # Deduplicate preserving order
    seen = set()
    unique: List[Tuple[str, str, int]] = []
    for item in found:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


def _extract_module_clk_hz(elem: ET.Element, params: Dict[str, str]) -> int:
    """Find the AXI/peripheral input clock frequency in Hz from a module's ports or params."""
    for p in elem.findall("./PORTS/PORT"):
        if p.get("TYPE", "").lower() == "clk" or "clk" in p.get("NAME", "").lower():
            f = parse_freq_hz(p.get("CLKFREQUENCY", "") or p.get("FREQ_HZ", ""), 0)
            if f > 0:
                return f
    for key in (
        "C_S_AXI_ACLK_FREQ_HZ",
        "C_S_AXI_CLK_FREQ_HZ",
        "C_AXI_ACLK_FREQ_HZ",
        "C_ACLK_FREQ_HZ",
        "C_CLK_FREQ_HZ",
    ):
        f = parse_freq_hz(params.get(key, ""), 0)
        if f > 0:
            return f
    return 100_000_000


def parse_hwh(hwh_path: Path, hw_dir: Optional[Path] = None) -> HardwareDesign:
    tree = ET.parse(hwh_path)
    root = tree.getroot()

    hw = HardwareDesign(hwh_path=hwh_path)
    sysinfo = root.find("SYSTEMINFO")
    if sysinfo is not None:
        hw.part = sysinfo.get("PART", "")
        hw.design_name = sysinfo.get("NAME", "")

    modules: Dict[str, ET.Element] = {}
    for mod in root.findall("./MODULES/MODULE"):
        inst = mod.get("INSTANCE", "")
        if inst:
            modules[inst] = mod

    # Locate the Zynq UltraScale+ MPSoC module
    ps_elem: Optional[ET.Element] = None
    for inst, elem in modules.items():
        mt = elem.get("MODTYPE", "").lower()
        if mt == "zynq_ultra_ps_e" or "zynq_ultra_ps_e" in elem.get("VLNV", "").lower():
            ps_elem = elem
            hw.ps_instance = inst
            break

    if ps_elem is None:
        raise RuntimeError(
            f"No Zynq UltraScale+ MPSoC (zynq_ultra_ps_e) module found in {hwh_path.name}. "
            "This environment targets ZynqMP Cortex-A53 designs."
        )

    hw.ps_params = {
        p.get("NAME", ""): p.get("VALUE", "")
        for p in ps_elem.findall("./PARAMETERS/PARAMETER")
    }

    # Processors present on ZynqMP
    hw.processors = [
        "psu_cortexa53_0",
        "psu_cortexa53_1",
        "psu_cortexa53_2",
        "psu_cortexa53_3",
        "psu_cortexr5_0",
        "psu_cortexr5_1",
        "psu_pmu_0",
    ]

    # CPU & Timestamp frequencies
    hw.cpu_freq_hz = (
        parse_freq_hz(hw.ps_params.get("PSU__CRF_APB__ACPU_CTRL__ACT_FREQMHZ", ""), 0, mhz_hint=True)
        or parse_freq_hz(hw.ps_params.get("PSU__APU__PERIPHERAL__FREQMHZ", ""), 0, mhz_hint=True)
        or 1_333_333_333
    )
    hw.timestamp_freq_hz = (
        parse_freq_hz(hw.ps_params.get("PSU__CRL_APB__TIMESTAMP_REF_CTRL__ACT_FREQMHZ", ""), 0, mhz_hint=True)
        or parse_freq_hz(hw.ps_params.get("PSU__PSS_REF_CLK__FREQMHZ", ""), 0, mhz_hint=True)
        or 99_999_999
    )

    # Parse MEMRANGE entries from PS (shows every PL peripheral + sometimes DDR/PS slaves)
    pl_memranges: Dict[str, List[Tuple[int, int, str, str]]] = {}
    all_mem_regions: List[MemoryRegion] = []
    for mr in ps_elem.findall("./MEMORYMAP/MEMRANGE"):
        inst = _clean_instance_name(mr.get("INSTANCE", ""))
        base = parse_int(mr.get("BASEVALUE", "0"))
        high = parse_int(mr.get("HIGHVALUE", "0"))
        mtype = mr.get("MEMTYPE", "REGISTER").upper()
        addrblock = mr.get("ADDRESSBLOCK", "")
        if not inst or high < base:
            continue
        if mtype == "MEMORY":
            all_mem_regions.append(MemoryRegion(inst, base, high, "MEMORY"))
        pl_memranges.setdefault(inst, []).append((base, high, mtype, addrblock))

    hw.memories = _parse_ddr_regions(hw.ps_params, all_mem_regions, hw_dir or hwh_path.parent)

    # 1. Add enabled ZynqMP PS peripherals
    for inst, modtype, base, high, en_keys, freq_keys, gic_irqs in ZYNQMP_PS_PERIPHERALS:
        if en_keys is not None:
            if not any(hw.ps_params.get(k, "0") == "1" for k in en_keys):
                continue
        clk = 0
        for fk in freq_keys:
            clk = parse_freq_hz(hw.ps_params.get(fk, ""), 0, mhz_hint=True)
            if clk > 0:
                break
        if clk == 0:
            clk = 99_999_999
        irq_map = {}
        if len(gic_irqs) == 1:
            irq_map["INTR"] = gic_irqs[0]
        else:
            for idx, q in enumerate(gic_irqs):
                irq_map[f"INTR_{idx}"] = q
        hw.peripherals.append(
            Peripheral(
                instance=inst,
                modtype=modtype,
                vlnv=f"xilinx.com:ip:{modtype}:1.0",
                baseaddr=base,
                highaddr=high,
                is_ps=True,
                params={},
                irqs=irq_map,
                clk_freq_hz=clk,
            )
        )

    # 2. Trace PL -> PS fabric interrupts
    hw.fabric_irqs = _trace_fabric_irqs(modules, ps_elem)
    irq_by_inst: Dict[str, Dict[str, int]] = {}
    for src_inst, src_port, gic_id in hw.fabric_irqs:
        irq_by_inst.setdefault(src_inst, {})[src_port] = gic_id

    # 3. Add all memory-mapped PL peripherals from MEMRANGE
    ps_inst_names = {p.instance for p in hw.peripherals}
    for inst, ranges in pl_memranges.items():
        if inst in ps_inst_names or inst == _clean_instance_name(hw.ps_instance):
            continue
        # Match module XML (handling flat or hierarchical names)
        mod_elem = modules.get(inst)
        if mod_elem is None:
            for m_name, m_el in modules.items():
                if _clean_instance_name(m_name) == inst:
                    mod_elem = m_el
                    break
        if mod_elem is None:
            continue
        modtype = mod_elem.get("MODTYPE", "unknown")
        vlnv = mod_elem.get("VLNV", "")
        params = {
            p.get("NAME", ""): p.get("VALUE", "")
            for p in mod_elem.findall("./PARAMETERS/PARAMETER")
        }
        clk = _extract_module_clk_hz(mod_elem, params)

        # Deduplicate ranges (a PL slave might appear under multiple HPM masters with same base/high)
        unique_ranges = []
        seen_r = set()
        for base, high, mtype, ab in ranges:
            if (base, high) not in seen_r:
                seen_r.add((base, high))
                unique_ranges.append((base, high, mtype, ab))

        for idx, (base, high, mtype, ab) in enumerate(unique_ranges):
            p_name = inst if idx == 0 else f"{inst}_{ab.lower() or idx}"
            hw.peripherals.append(
                Peripheral(
                    instance=p_name,
                    modtype=modtype,
                    vlnv=vlnv,
                    baseaddr=base,
                    highaddr=high,
                    is_ps=False,
                    params=params,
                    irqs=dict(irq_by_inst.get(inst, {})),
                    clk_freq_hz=clk,
                )
            )

    return hw
