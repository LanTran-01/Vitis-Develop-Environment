"""Inspect an .xsa archive without Vitis or Vivado: list CPUs, memory map, serial IPs, and peripherals."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from common import BUILD_DIR, ProjectConfig, die, extract_xsa, find_hwh, find_xsa, say
from hwh_parser import parse_hwh


def fmt_size(n: int) -> str:
    if n >= 1024 ** 3 and n % (1024 ** 3) == 0:
        return f"{n // (1024 ** 3)} GB"
    if n >= 1024 ** 2:
        return f"{n / (1024 ** 2):.1f} MB"
    if n >= 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n} B"


def main() -> None:
    cfg = ProjectConfig()
    xsa = find_xsa(cfg)
    tmp_dir = BUILD_DIR / "_xsa_info_tmp"
    try:
        extract_xsa(xsa, tmp_dir)
        hwh = find_hwh(tmp_dir)
        hw = parse_hwh(hwh, tmp_dir)
    except Exception as exc:
        die(str(exc))
    finally:
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir, ignore_errors=True)

    print(f"XSA         : {xsa}")
    print(f"HWH         : {hwh.name}")
    if hw.part:
        print(f"Device Part : {hw.part}")
    if hw.design_name:
        print(f"Design      : {hw.design_name}")
    print(f"A53 Clock   : {hw.cpu_freq_hz / 1e6:.2f} MHz")
    print(f"Timestamp   : {hw.timestamp_freq_hz / 1e6:.2f} MHz")
    print()

    print("Processors:")
    for p in hw.processors:
        tag = "supported (64-bit)" if p.startswith("psu_cortexa53_") else "present in SoC"
        print(f"  {p:<22} {tag}")
    print()

    print("Memory Regions:")
    for m in hw.memories:
        print(f"  {m.name:<22} 0x{m.baseaddr:010X} - 0x{m.highaddr:010X}  ({fmt_size(m.size)})")
    print()

    print("Serial / Debug IPs (candidates for stdout / stdin in config\\project.cfg):")
    for s in hw.serial_ips():
        src = "PS" if s.is_ps else "PL"
        print(f"  {s.instance:<24} {s.modtype:<20} 0x{s.baseaddr:08X}  ({src}, {s.clk_freq_hz / 1e6:.2f} MHz)")
    print()

    pl_periphs = [p for p in hw.peripherals if not p.is_ps]
    ps_periphs = [p for p in hw.peripherals if p.is_ps]

    print(f"Enabled PS Peripherals ({len(ps_periphs)}):")
    for p in ps_periphs:
        irqs = f"  IRQ={list(p.irqs.values())}" if p.irqs else ""
        print(f"  {p.instance:<24} {p.modtype:<20} 0x{p.baseaddr:08X}{irqs}")
    print()

    print(f"PL Peripherals ({len(pl_periphs)}):")
    if not pl_periphs:
        print("  (none)")
    for p in pl_periphs:
        irqs = f"  IRQ={p.irqs}" if p.irqs else ""
        print(f"  {p.instance:<24} {p.modtype:<20} 0x{p.baseaddr:08X} - 0x{p.highaddr:08X}{irqs}")

    if hw.fabric_irqs:
        print()
        print("Fabric Interrupts (PL -> GIC SPI):")
        for inst, port, gid in hw.fabric_irqs:
            print(f"  XPAR_FABRIC_{inst.upper()}_{port.upper()}_INTR = {gid}")


if __name__ == "__main__":
    main()
