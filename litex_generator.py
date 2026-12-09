#!/usr/bin/env python3

#
# This file is based on a file that is part of LiteX.
#
# Copyright (c) 2022 Florent Kermarrec <florent@enjoy-digital.fr>
# Copyright (?) 2025 Sven Krause <sven.krause@fh-dortmund.de> 
#
# SPDX-License-Identifier: BSD-2-Clause

import argparse
import inspect
import ipaddress
import shutil
import yaml
import sys
import os

from dataclasses import dataclass, field, fields
from typing import Callable

#from migen import *

from litex.build.generic_platform import *
from litex.soc.integration.soc_core import *
from litex.soc.integration.soc import SoC, SoCRegion
from litex.soc.integration.builder import *

from generator_aux_CSR import *
from generator_aux_CRG import *
from generator_aux_DMA import *         

# IOs/Interfaces -----------------------------------------------------------------------------------

def make_io(inst_name, ports):
    _ios = []
    for port in ports.values():
        name = inst_name + "_" + port['name']
        size = port['size']
        element = (name, 0, Pins(size))
        _ios.append(element)
    return _ios    

def get_common_ios():
    return [
        # Clk/Rst.
        ("clk", 0, Pins(1)),
        ("rst", 0, Pins(1)),
    ]

def get_uart_ios():
    return [
        # Serial
        ("uart", 0,
            Subsignal("tx",  Pins(1)),
            Subsignal("rx", Pins(1)),
        )
    ]
    
#more dummy IO ressources for testing use of the ecosystem cores
def get_i2c_io():
    return [
        ("i2cmaster", 0,
            Subsignal("scl", Pins(1)),
            Subsignal("sda", Pins(1)),
        )
    ]
def get_spi_master_io():
    return [
        ("spimaster", 0,
            Subsignal("clk", Pins(1)),
            Subsignal("cs_n", Pins(1)),
            Subsignal("mosi", Pins(1)),
            Subsignal("miso", Pins(1)),
        )
    ] 

def get_SDcard_io():
    return [
        ("sdcard", 0,
            Subsignal("data", Pins(4)),
            Subsignal("cmd", Pins(1)),
            Subsignal("clk", Pins(1)),
            Subsignal("cd", Pins(1)),
        )
    ]

def get_spiSDcard_io(pmod):
    return [
        ("spisdcard", 0,
            Subsignal("clk",  Pins(f"{pmod}:3")),
            Subsignal("mosi", Pins(f"{pmod}:1"), Misc("PULLUP=true")),
            Subsignal("cs_n", Pins(f"{pmod}:0"), Misc("PULLUP=true")),
            Subsignal("miso", Pins(f"{pmod}:2"), Misc("PULLUP=true")),
        )
    ]

def get_debug_ios(debug_width=8):
    return [
        ("debug", 0, Pins(debug_width)),
    ]

# Bus interfaces -----------------------------------------------------------------------------------

BUS_INTERFACES = {
    "wishbone": lambda data_width, address_width: wishbone.Interface(data_width=data_width, adr_width=address_width),
    "axi-lite": lambda data_width, address_width: axi.AXILiteInterface(data_width=data_width, address_width=address_width),
    #TODO: Test if AXI works properly!
    "axi":      lambda data_width, address_width: axi.AXIInterface(data_width=data_width, address_width=address_width),
}

def make_bus_interface(standard, data_width, address_width):
    return BUS_INTERFACES[standard](data_width, address_width)

# Platform -----------------------------------------------------------------------------------------

class Platform(GenericPlatform):
    def build(self, fragment, build_dir, build_name, **kwargs):
        os.makedirs(build_dir, exist_ok=True)
        os.chdir(build_dir)
        conv_output = self.get_verilog(fragment, name=build_name, hierarchical=kwargs['hierarchical'])
        conv_output.write(f"{build_name}.v")

# Supported devices --------------------------------------------------------------------------------
# Imports are done lazily so that only the toolchain support for the selected device is needed.

@dataclass(frozen=True)
class DeviceSpec:
    make_platform: Callable   # (io) -> platform
    make_crg:      Callable   # (platform, sys_clk_freq, ref_clk_freq) -> crg

def _platform_gatemate(io):
    from litex.build.colognechip.platform import CologneChipPlatform
    return CologneChipPlatform(device="CCGM1A1", io=io, toolchain="peppercorn")

def _platform_ecp5(io):
    from litex.build.lattice import LatticeECP5Platform
    #note: I put the "diamond" toolchain so that litex shuts up
    #TODO: Check if that means missing some key generated files...
    return LatticeECP5Platform(device="DUMMY", io=io, toolchain="diamond")

def _platform_ice40(io):
    return LatticeiCE40Helper(device="DUMMY", io=io)

def _platform_xilinx_s7(io):
    from litex.build.xilinx import Xilinx7SeriesPlatform
    return Xilinx7SeriesPlatform(device="DUMMY", io=io, toolchain="vivado")

def _platform_xilinx_s6(io):
    from litex.build.xilinx import XilinxSpartan6Platform
    return XilinxSpartan6Platform(device="DUMMY", io=io, toolchain="vivado")

def _platform_xilinx_us(io):
    from litex.build.xilinx import XilinxUSPlatform
    return XilinxUSPlatform(device="DUMMY", io=io, toolchain="vivado")

def _platform_xilinx_usp(io):
    from litex.build.xilinx import XilinxUSPPlatform
    return XilinxUSPPlatform(device="DUMMY", io=io, toolchain="vivado")

#TODO: Maybe add more specific device options; may be relevant e.g. for iCE40 devices
DEVICES = {
    "Gatemate":   DeviceSpec(_platform_gatemate,   lambda p, s, r: CRG_CCGM(p, s, r)),
    "LatticeECP5":DeviceSpec(_platform_ecp5,       lambda p, s, r: CRG_LatticeECP5(p, s, r)),
    "iCE40":      DeviceSpec(_platform_ice40,      lambda p, s, r: CRGLatticeiCE40(p, s, r)),
    "XilinxS7":   DeviceSpec(_platform_xilinx_s7,  lambda p, s, r: CRG_Xilinx7Series(p, s, r)),
    "XilinxS6":   DeviceSpec(_platform_xilinx_s6,  lambda p, s, r: CRG_XilinxSpartan6(p, s, r)),
    "XilinxUS":   DeviceSpec(_platform_xilinx_us,  lambda p, s, r: CRG_XilinxUltrascale(p, s, r)),
    "XilinxUSP":  DeviceSpec(_platform_xilinx_usp, lambda p, s, r: CRG_XilinxUltrascalePlus(p, s, r)),
}
NOT_IMPLEMENTED_DEVICES = ("Altera",)   # selectable in the GUI, but no platform/CRG yet

# Ethernet -----------------------------------------------------------------------------------------
# Ethernet is only supported on real devices: the LiteEth PHYs need the device-specific reset
# synchronizers, DDR blocks and transceiver primitives, which the generic platform does not provide.
# All pads are named "eth_clocks" / "eth" (usual LiteX names), so they appear as eth_* ports of the
# generated SoC module.

def _liteeth_import(module, name, what):
    """Imports a PHY class, with a clear message if the installed LiteEth does not have it."""
    try:
        return getattr(__import__(module, fromlist=[name]), name)
    except (ImportError, AttributeError):
        raise ConfigError(
            f"{what} needs a newer LiteEth than the one installed in the container "
            f"({module}.{name} not found). It is available in LiteEth master (after release 2026.08).")

# MII / RMII (external PHY chip) -------------------------------------------------------------------

def _eth_mii(soc, platform, opts):
    from liteeth.phy import LiteEthPHYMII
    platform.add_extension([
        ("eth_clocks", 0,
            Subsignal("tx", Pins(1)),
            Subsignal("rx", Pins(1)),
        ),
        ("eth", 0,
            Subsignal("rst_n",   Pins(1)),
            Subsignal("mdio",    Pins(1)),
            Subsignal("mdc",     Pins(1)),
            Subsignal("rx_dv",   Pins(1)),
            Subsignal("rx_data", Pins(4)),
            Subsignal("tx_en",   Pins(1)),
            Subsignal("tx_data", Pins(4)),
        ),
    ])
    return LiteEthPHYMII(clock_pads=platform.request("eth_clocks"), pads=platform.request("eth"))

def _eth_rmii(soc, platform, opts):
    from liteeth.phy import LiteEthPHYRMII
    platform.add_extension([
        ("eth_clocks", 0,
            Subsignal("ref_clk", Pins(1)),
        ),
        ("eth", 0,
            Subsignal("rst_n",   Pins(1)),
            Subsignal("mdio",    Pins(1)),
            Subsignal("mdc",     Pins(1)),
            Subsignal("crs_dv",  Pins(1)),
            Subsignal("rx_data", Pins(2)),
            Subsignal("tx_en",   Pins(1)),
            Subsignal("tx_data", Pins(2)),
        ),
    ])
    # refclk_cd=None: the 50 MHz reference clock comes from the PHY chip / oscillator
    # (eth_clocks_ref_clk is an input), so the CRG does not need to provide an "eth" clock.
    return LiteEthPHYRMII(clock_pads=platform.request("eth_clocks"), pads=platform.request("eth"),
        refclk_cd=None)

# 10BASE-T (twisted pair on FPGA I/Os, LiteEth master only) ----------------------------------------

def _eth_10baset(soc, platform, opts):
    phy_cls = _liteeth_import("liteeth.phy", "LiteEthPHY10BASET", "The 10BASE-T PHY")
    # Line driver/receiver outside of the core (as in the LiteEth standalone generator): the wrapper
    # drives the transmit pair from eth_tx/eth_tx_en and feeds the received signal to eth_rx.
    platform.add_extension([
        ("eth", 0,
            Subsignal("tx",    Pins(1)),
            Subsignal("tx_en", Pins(1)),
            Subsignal("rx",    Pins(1)),
        ),
    ])
    # The PHY runs from sys, which must be a multiple of 20 MHz and >= 60 MHz (checked in GeneratorOpts).
    return phy_cls(pads=platform.request("eth"), clk_freq=opts.sys_clk_freq, refclk_cd="sys")

# 1000BASE-X on transceivers -----------------------------------------------------------------------
# The transceiver data pins are top-level ports. eth_refclk is the reference clock *after* the
# dedicated transceiver clock buffer (e.g. IBUFDS_GTE2 in the wrapper), as in the LiteEth generator.
# eth_link_up shows the state of the link; the PHY reset is a CSR (ethphy_reset).

def _basex_xilinx_pads(platform):
    platform.add_extension([
        ("eth", 0,
            Subsignal("refclk",  Pins(1)),
            Subsignal("txp",     Pins(1)),
            Subsignal("txn",     Pins(1)),
            Subsignal("rxp",     Pins(1)),
            Subsignal("rxn",     Pins(1)),
            Subsignal("link_up", Pins(1)),
        ),
    ])
    return platform.request("eth")

def _eth_basex_a7(soc, platform, opts):
    from liteeth.phy import A7_1000BASEX
    try:
        from liteeth.phy.serial.gtp_7series import QPLLSettings, QPLL   # LiteEth master
    except ImportError:
        from liteeth.phy.a7_gtp import QPLLSettings, QPLL               # LiteEth <= 2026.08
    pads = _basex_xilinx_pads(platform)
    # The Artix-7 PHY does not create its PLL: instantiate the GTP QPLL (settings of the LiteEth generator).
    soc.ethphy_qpll = qpll = QPLL(pads.refclk, QPLLSettings(
        refclksel  = 0b001,
        fbdiv      = 4,
        fbdiv_45   = {125e6: 5, 156.25e6: 4}[opts.eth_refclk_freq],
        refclk_div = 1,
    ))
    phy = A7_1000BASEX(qpll_channel=qpll.channels[0], data_pads=pads, sys_clk_freq=opts.sys_clk_freq)
    soc.comb += pads.link_up.eq(phy.link_up)
    return phy

def _eth_basex_xilinx(class_name, refclk_from_fabric=None):
    def make(soc, platform, opts):
        phy_cls = _liteeth_import("liteeth.phy", class_name, f"The {class_name} PHY")
        pads   = _basex_xilinx_pads(platform)
        kwargs = dict(refclk_or_clk_pads=pads.refclk, data_pads=pads, sys_clk_freq=opts.sys_clk_freq,
                      refclk_freq=opts.eth_refclk_freq)
        if refclk_from_fabric is not None:
            kwargs["refclk_from_fabric"] = refclk_from_fabric
        phy = phy_cls(**kwargs)
        soc.comb += pads.link_up.eq(phy.link_up)
        return phy
    return make

def _eth_basex_gatemate(soc, platform, opts):
    phy_cls = _liteeth_import("liteeth.phy.serial.basex.wrappers.serdes_gatemate", "GateMate_1000BASEX",
        "The GateMate 1000BASE-X PHY")
    # The SerDes uses dedicated pins and its own reference clock input, so only link_up is a port.
    platform.add_extension([("eth", 0, Subsignal("link_up", Pins(1)))])
    pads = platform.request("eth")
    phy  = phy_cls(sys_clk_freq=opts.sys_clk_freq, ref_clk_freq=opts.eth_refclk_freq)
    soc.comb += pads.link_up.eq(phy.link_up)
    return phy

# PHY table ----------------------------------------------------------------------------------------

REAL_DEVICES = tuple(DEVICES)

@dataclass(frozen=True)
class EthPhySpec:
    make:         Callable          # (soc, platform, opts) -> PHY; adds its pads to the platform
    devices:      tuple             # devices the PHY can be used with
    refclk_freqs: tuple = ()        # allowed eth_refclk_freq values (transceivers only)
    data_width:   int   = 8         # core data width for add_etherbone (32 -> core runs in sys)
    timing_constraints: bool = True # False if the PHY runs from sys (no own clocks to constrain)

ETH_PHYS = {
    # MII/RMII/10BASE-T only use SDR logic and reset synchronizers, so they work with all real devices.
    "MII":      EthPhySpec(_eth_mii,     REAL_DEVICES),
    "RMII":     EthPhySpec(_eth_rmii,    REAL_DEVICES),
    "10BASE-T": EthPhySpec(_eth_10baset, REAL_DEVICES, timing_constraints=False),
    # 1000BASE-X: one entry per transceiver type.
    "1000BASE-X (Artix-7 GTP)":      EthPhySpec(_eth_basex_a7,                         ("XilinxS7",),
                                                refclk_freqs=(125e6, 156.25e6)),
    "1000BASE-X (Kintex-7 GTX)":     EthPhySpec(_eth_basex_xilinx("K7_1000BASEX"),     ("XilinxS7",),
                                                refclk_freqs=(200e6,)),
    "1000BASE-X (UltraScale GTH)":   EthPhySpec(_eth_basex_xilinx("KU_1000BASEX"),     ("XilinxUS",),
                                                refclk_freqs=(200e6, 156.25e6)),
    "1000BASE-X (UltraScale+ GTH)":  EthPhySpec(_eth_basex_xilinx("USP_GTH_1000BASEX", refclk_from_fabric=True),
                                                ("XilinxUSP",), refclk_freqs=(200e6, 156.25e6)),
    "1000BASE-X (UltraScale+ GTY)":  EthPhySpec(_eth_basex_xilinx("USP_GTY_1000BASEX", refclk_from_fabric=True),
                                                ("XilinxUSP",), refclk_freqs=(200e6, 156.25e6)),
    # GateMate: 32-bit PHY at 31.25 MHz, so the core runs at 32 bit in sys (sys_clk_freq >= 31.25 MHz).
    "1000BASE-X (GateMate SerDes)":  EthPhySpec(_eth_basex_gatemate, ("Gatemate",),
                                                refclk_freqs=(100e6,), data_width=32),
}

# eth_mode None (or "None") disables Ethernet.
#   Etherbone:      hardware UDP/IP stack with Etherbone (Wishbone master), no CPU needed.
#   Etherbone+MAC:  hybrid mode, add_etherbone(with_ethmac=True): the CPU gets a software MAC
#                   on the same PHY, with its own MAC and IP addresses. Requires a CPU.
ETH_MODES = ("Etherbone", "Etherbone+MAC")

def parse_int(value):
    """Integers may be given as YAML numbers or as strings like "0x10e2d5000000"."""
    if isinstance(value, bool):
        raise ValueError(f"expected an integer, got {value!r}")
    if isinstance(value, int):
        return value
    return int(str(value).strip(), 0)

# Configuration ------------------------------------------------------------------------------------
# The YAML file stays flat. It contains
#   - options of this generator          -> GeneratorOpts
#   - options of SoCCore                 -> passed on to SoCCore
#   - options of the LiteX Builder       -> passed on to Builder
# The split is done by load_config(); nothing else in this script reads raw config dicts.

class ConfigError(ValueError):
    pass

@dataclass
class ExternalModule:
    key:           str
    instance_name: str
    ports:         dict
    source:        str | None = None   # None -> no Verilog source: ports are wired to CSRs only
    module_name:   str | None = None
    parameters:    dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, key, entry):
        where = f"external_modules.{key}"
        if not isinstance(entry, dict):
            raise ConfigError(f"{where}: expected a mapping, got {type(entry).__name__}")

        source = entry.get("source")
        if source in (None, "None"):       # the GUI writes the string "None"
            source = None

        required = ["instance_name", "ports"] + (["module_name"] if source else [])
        missing = [k for k in required if entry.get(k) is None]
        if missing:
            raise ConfigError(f"{where}: missing {', '.join(missing)}")

        ports = entry["ports"]
        if not isinstance(ports, dict):
            raise ConfigError(f"{where}.ports: expected a mapping")
        for pkey, port in ports.items():
            if not isinstance(port, dict) or "name" not in port:
                raise ConfigError(f"{where}.ports.{pkey}: expected a mapping with a 'name'")
            if source is None:  # CSR-only module: size and direction are needed for wiring
                for attr in ("size", "direction"):
                    if attr not in port:
                        raise ConfigError(f"{where}.ports.{pkey}: missing '{attr}'")
                if port["direction"] not in ("in", "out"):
                    raise ConfigError(
                        f"{where}.ports.{pkey}: direction must be 'in' or 'out', got {port['direction']!r}")

        return cls(
            key           = key,
            instance_name = entry["instance_name"],
            ports         = ports,
            source        = source,
            module_name   = entry.get("module_name"),
            parameters    = entry.get("parameters") or {},
        )

@dataclass
class GeneratorOpts:
    """Options that are specific to this generator (everything not meant for SoCCore/Builder)."""
    # General
    name:          str = "litex_soc"
    device:        str = "Generic"
    auto_pll:      bool = False
    sys_clk_freq:  float = 50e6
    ref_clk_freq:  float | None = None
    hierarchical:  bool = False         # forwarded to the Verilog conversion in Platform.build

    # Peripherals
    soft_i2c:      bool = False
    hard_i2c:      bool = False
    i2c_interrupt: bool = False
    soft_spi:      bool = False
    hard_spi:      bool = False
    SDcard:        bool = False
    oe_dma_width:  int | None = None

    # Ethernet (real devices only, see ETH_PHYS / ETH_MODES)
    eth_mode:        str | None = None          # None -> no Ethernet
    eth_phy:         str = "RMII"
    eth_ip_address:  str = "192.168.1.50"
    eth_mac_address: int | str = 0x10e2d5000000
    eth_udp_port:    int | str = 1234
    eth_refclk_freq: float | None = None        # transceiver PHYs only; None -> first allowed value
    # Software MAC of the CPU in hybrid mode (eth_mode "Etherbone+MAC")
    eth_cpu_mac_address: int | str = 0x10e2d5000001
    eth_cpu_local_ip:    str = "192.168.1.51"
    eth_cpu_remote_ip:   str = "192.168.1.100"

    # External bus interfaces (the bus_* options are also handed to SoCCore)
    bus_standard:                  str = "wishbone"
    bus_data_width:                int = 32
    bus_address_width:             int = 32
    external_bus_slave_interface:  bool = False
    external_bus_master_interface: bool = False
    external_bus_region_origin:    int | None = None
    external_bus_region_size:      int | None = None
    external_bus_region_cached:    bool = True

    # External (Verilog) modules, see ExternalModule
    external_modules: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, cfg):
        names = {f.name for f in fields(cls)}
        # A value of None (YAML null / "None") means "use the default"
        return cls(**{k: v for k, v in cfg.items() if k in names and v is not None})

    def __post_init__(self):
        errors = self._check()
        if errors:
            raise ConfigError("Invalid configuration:\n  - " + "\n  - ".join(errors))
        self.sys_clk_freq = int(self.sys_clk_freq)
        if self.ref_clk_freq is not None:
            self.ref_clk_freq = int(self.ref_clk_freq)
        if self.eth_mode is not None:   # values are only checked (and used) with Ethernet enabled
            self.eth_mac_address     = parse_int(self.eth_mac_address)
            self.eth_udp_port        = parse_int(self.eth_udp_port)
            self.eth_cpu_mac_address = parse_int(self.eth_cpu_mac_address)
            refclk_freqs = ETH_PHYS[self.eth_phy].refclk_freqs
            if refclk_freqs and self.eth_refclk_freq is None:
                self.eth_refclk_freq = refclk_freqs[0]

    def modules(self):
        return [ExternalModule.from_dict(k, v) for k, v in self.external_modules.items()]

    def _check(self):
        errors = []

        for f in fields(self):
            if f.type is bool and not isinstance(getattr(self, f.name), bool):
                errors.append(f"{f.name}: expected true/false, got {getattr(self, f.name)!r}")

        for attr in ("sys_clk_freq", "ref_clk_freq"):
            val = getattr(self, attr)
            if val is not None and (isinstance(val, bool) or not isinstance(val, (int, float)) or val <= 0):
                errors.append(f"{attr}: expected a positive number, got {val!r}")

        for attr in ("bus_data_width", "bus_address_width"):
            val = getattr(self, attr)
            if isinstance(val, bool) or not isinstance(val, int) or val <= 0:
                errors.append(f"{attr}: expected a positive integer, got {val!r}")

        if self.bus_standard not in BUS_INTERFACES:
            errors.append(f"bus_standard: {self.bus_standard!r} is not one of {', '.join(BUS_INTERFACES)}")

        if self.device in NOT_IMPLEMENTED_DEVICES:
            errors.append(f"device: {self.device!r} is not implemented yet")
        elif self.device != "Generic" and self.device not in DEVICES:
            errors.append(
                f"device: {self.device!r} is not a recognized device type "
                f"(expected Generic, {', '.join(DEVICES)})")
        elif self.auto_pll is True and self.device != "Generic" and self.ref_clk_freq is None:
            errors.append("ref_clk_freq: required when auto_pll is enabled for a non-generic device")

        # Both variants request the same pads/instance name.
        if self.soft_i2c and self.hard_i2c:
            errors.append("soft_i2c and hard_i2c are mutually exclusive")
        if self.soft_spi and self.hard_spi:
            errors.append("soft_spi and hard_spi are mutually exclusive")

        errors += self._check_ethernet()

        if self.external_bus_master_interface:
            for attr in ("external_bus_region_origin", "external_bus_region_size"):
                if getattr(self, attr) is None:
                    errors.append(f"{attr}: required when external_bus_master_interface is enabled")

        if not isinstance(self.external_modules, dict):
            errors.append("external_modules: expected a mapping of module entries")
        else:
            seen = set()
            for key, entry in self.external_modules.items():
                try:
                    mod = ExternalModule.from_dict(key, entry)
                except ConfigError as e:
                    errors.append(str(e))
                    continue
                if mod.instance_name in seen:
                    errors.append(f"external_modules.{key}: duplicate instance_name {mod.instance_name!r}")
                seen.add(mod.instance_name)

        return errors

    def _check_ethernet(self):
        errors = []
        if self.eth_mode is None:
            return errors

        if self.eth_mode not in ETH_MODES:
            errors.append(f"eth_mode: {self.eth_mode!r} is not one of None, {', '.join(ETH_MODES)}")
        if self.device not in DEVICES:
            errors.append(f"eth_mode: Ethernet requires a real device, got device {self.device!r}")

        spec = ETH_PHYS.get(self.eth_phy)
        if spec is None:
            errors.append(f"eth_phy: {self.eth_phy!r} is not one of {', '.join(ETH_PHYS)}")
        else:
            if self.device in DEVICES and self.device not in spec.devices:
                errors.append(f"eth_phy: {self.eth_phy} is not supported on device {self.device!r}")
            errors += self._check_eth_clocks(spec)

        def check_ip(attr):
            try:
                ipaddress.IPv4Address(str(getattr(self, attr)))
            except ValueError:
                errors.append(f"{attr}: {getattr(self, attr)!r} is not a valid IPv4 address")

        def check_mac(attr):
            try:
                if not 0 <= parse_int(getattr(self, attr)) < 2**48:
                    raise ValueError
            except (TypeError, ValueError):
                errors.append(f"{attr}: expected a 48-bit integer, got {getattr(self, attr)!r}")

        check_ip("eth_ip_address")
        check_mac("eth_mac_address")
        try:
            if not 0 < parse_int(self.eth_udp_port) < 2**16:
                raise ValueError
        except (TypeError, ValueError):
            errors.append(f"eth_udp_port: expected a port number (1-65535), got {self.eth_udp_port!r}")

        # Hybrid mode: the CPU's software MAC needs its own MAC and IP address (add_etherbone rejects
        # equal values). That a CPU is selected is checked in load_config (cpu_type is a SoCCore option).
        if self.eth_mode == "Etherbone+MAC":
            for attr in ("eth_cpu_local_ip", "eth_cpu_remote_ip"):
                check_ip(attr)
            check_mac("eth_cpu_mac_address")
            try:
                if parse_int(self.eth_cpu_mac_address) == parse_int(self.eth_mac_address):
                    errors.append("eth_cpu_mac_address: must differ from eth_mac_address (Etherbone)")
            except (TypeError, ValueError):
                pass    # already reported
            if str(self.eth_cpu_local_ip) == str(self.eth_ip_address):
                errors.append("eth_cpu_local_ip: must differ from eth_ip_address (Etherbone)")

        return errors

    def _check_eth_clocks(self, spec):
        errors = []
        # Transceiver reference clock
        if spec.refclk_freqs:
            if self.eth_refclk_freq is not None and self.eth_refclk_freq not in spec.refclk_freqs:
                allowed = ", ".join(f"{f/1e6:g} MHz" for f in spec.refclk_freqs)
                errors.append(f"eth_refclk_freq: {self.eth_refclk_freq/1e6:g} MHz is not supported by "
                              f"{self.eth_phy} (allowed: {allowed})")
        # 10BASE-T runs from sys: a multiple of 20 MHz (half-bit time), at least 60 MHz (receiver).
        if self.eth_phy == "10BASE-T" and isinstance(self.sys_clk_freq, (int, float)):
            if self.sys_clk_freq < 60e6 or self.sys_clk_freq % 20e6 != 0:
                errors.append(f"sys_clk_freq: 10BASE-T needs a multiple of 20 MHz of at least 60 MHz, "
                              f"got {self.sys_clk_freq/1e6:g} MHz")
        # 32-bit PHYs (GateMate 1000BASE-X at 31.25 MHz): the 32-bit core in sys must carry 1 Gbps.
        if spec.data_width == 32 and isinstance(self.sys_clk_freq, (int, float)) and self.sys_clk_freq < 31.25e6:
            errors.append(f"sys_clk_freq: {self.eth_phy} needs at least 31.25 MHz, "
                          f"got {self.sys_clk_freq/1e6:g} MHz")
        return errors

@dataclass
class Config:
    gen:     GeneratorOpts
    soc:     dict    # keyword arguments for SoCCore
    builder: dict    # keyword arguments for Builder

# Config loading -----------------------------------------------------------------------------------

#The GUI writes these as plain strings; real YAML booleans/null work as well.
STRING_SENTINELS = {"False": False, "True": True, "None": None}
#PyYAML reads e.g. "50e6" as a string, so frequencies are converted explicitly.
FREQUENCY_KEYS = ("sys_clk_freq", "ref_clk_freq", "eth_refclk_freq")

def _param_names(func):
    """Names of the named (non **kwargs) parameters of a callable, without self."""
    return {
        name for name, p in inspect.signature(func).parameters.items()
        if name != "self" and p.kind not in (p.VAR_KEYWORD, p.VAR_POSITIONAL)
    }

def _parse_override(item):
    key, sep, value = item.partition("=")
    key = key.strip()
    if not sep or not key:
        raise ConfigError(f"Invalid --set argument {item!r}, expected KEY=VALUE")
    return key, yaml.safe_load(value)

def read_config_file(filename, overrides=()):
    """Read the flat YAML file and convert it to Python values (no splitting yet)."""
    with open(filename) as f:
        raw = yaml.safe_load(f)
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{filename}: expected a mapping at the top level")

    for item in overrides:
        key, value = _parse_override(item)
        raw[key] = value

    # Convert YAML elements to Python/LiteX ------------------------------------------------------
    config = {}
    for key, value in raw.items():
        if isinstance(value, str) and value in STRING_SENTINELS:
            value = STRING_SENTINELS[value]
        if key in FREQUENCY_KEYS and value is not None:
            try:
                value = float(value)
            except (TypeError, ValueError):
                raise ConfigError(f"{key}: expected a number, got {value!r}")
        config[key] = value
    return config

def load_config(filename, overrides=()):
    """Read the YAML file and sort its keys into generator, SoCCore and Builder arguments."""
    cfg = read_config_file(filename, overrides)
    gen = GeneratorOpts.from_dict(cfg)

    gen_keys     = {f.name for f in fields(GeneratorOpts)}
    builder_keys = _param_names(Builder.__init__) - {"soc"}
    soc_keys     = (_param_names(SoCCore.__init__) | _param_names(SoC.__init__)) - {"platform"}

    soc, builder, unknown = {}, {}, []
    for key, value in cfg.items():
        if key in gen_keys:     # generator option; shared ones (bus_*) are handed to SoCCore by the SoC
            continue
        known = False
        if key in builder_keys:
            builder[key] = value
            known = True
        if key in soc_keys:
            soc[key] = value
            known = True
        if not known:
            soc[key] = value    # same as before: unknown keys still go to SoCCore ...
            unknown.append(key)
    if unknown:                 # ... but typos are now visible
        print(f"Warning: unrecognized config keys (passed to SoCCore unchanged): {', '.join(unknown)}",
              file=sys.stderr)

    # Hybrid Ethernet mode gives the CPU a software MAC, so a CPU is required.
    if gen.eth_mode == "Etherbone+MAC" and "cpu_type" in soc and soc["cpu_type"] is None:
        raise ConfigError("eth_mode: Etherbone+MAC (hybrid mode) requires a CPU, but cpu_type is None")

    # We only generate sources here; the build itself is done by the user's own flow.
    builder["build_backend"]    = "litex"
    builder["compile_gateware"] = False

    return Config(gen=gen, soc=soc, builder=builder)

# LiteX SoC Generator ------------------------------------------------------------------------------
#added some arguments to the SoCGenerator Class
class LiteXSoCGenerator(SoCMini):
    def __init__(self, opts: GeneratorOpts, soc_kwargs: dict):
        soc_kwargs = dict(soc_kwargs)   # never modify the caller's dict

        platform = self._create_platform_and_crg(opts)

        # SoC -----------------------------------------------------------------------------------------
        platform.add_extension(get_uart_ios())
        platform.name = opts.name
        if soc_kwargs.get("uart_name", "serial") == "serial":
            soc_kwargs["uart_name"] = "uart"
        #TODO: Check for useful UART options
        soc_kwargs.setdefault("ident", f"LiteX standalone SoC - {opts.name}")
        # The bus options are used by this generator as well, so SoCCore must see the same values.
        soc_kwargs.update(
            bus_standard      = opts.bus_standard,
            bus_data_width    = opts.bus_data_width,
            bus_address_width = opts.bus_address_width,
        )

        if opts.device == "iCE40":
            # Integrated ROM/SRAM are too large for iCE40, the UP5K has specific SPRAM instead.
            soc_kwargs["integrated_sram_size"] = 0
            soc_kwargs["integrated_rom_size"]  = 0
        SoCCore.__init__(self, platform, clk_freq=opts.sys_clk_freq, **soc_kwargs)
        if opts.device == "iCE40":
            self._add_ice40_memory()

        self._add_peripherals(opts)
        self._add_ethernet(opts)
        self._add_external_modules(opts)

        #TODO: Test this!
        if opts.oe_dma_width:
            platform.add_extension(openeye_dma_io(data_width=opts.oe_dma_width)) #data_width is width of dma interface 
            openEyeTest = OpenEyeDmaWb(self, name="openeye_dma", dma_width=opts.oe_dma_width)
            self.add_module("openeye_dma", module=openEyeTest)

        self._add_bus_interfaces(opts)

        # Debug ------------------------------------------------------------------------------------
        #TODO: Implement more elegant debug port creation
        platform.add_extension(get_debug_ios())
        debug_pads = platform.request("debug")
        self.comb += [
            # Export Signal(s) for debug.
            debug_pads[0].eq(0), # 0.
            debug_pads[1].eq(1), # 1.
            # Etc...
        ]

    # Platform and CRG -------------------------------------------------------------------------------
    def _create_platform_and_crg(self, opts):
        base_io = get_common_ios()     #start with minimal io for all platforms

        # Platform: a real device always gets its own platform (needed e.g. for the vendor-specific
        # reset synchronizers and DDR blocks of Ethernet PHYs), independent of auto_pll.
        if opts.device == "Generic":
            platform = Platform(device="", io=base_io)
        else:
            platform = DEVICES[opts.device].make_platform(base_io)     # validated in GeneratorOpts

        # CRG: auto_pll only selects between the device-specific PLL CRG and the simple CRG.
        if opts.auto_pll and opts.device != "Generic":
            self.crg = DEVICES[opts.device].make_crg(platform, opts.sys_clk_freq, opts.ref_clk_freq)
        else:
            #Use dummy CRG without PLL. User must take care of clocking.
            self.submodules.crg = CRG(
                clk = platform.request("clk"),
                rst = platform.request("rst"),
            )
        return platform

    # iCE40 memory -----------------------------------------------------------------------------------
    #TODO: Maybe make a more dynamic system beyond this very basic support for iCE40?
    def _add_ice40_memory(self):
        from litex.soc.cores.ram.lattice_ice40 import Up5kSPRAM

        # 128KB SPRAM (used as 64kB SRAM / 64kB RAM) -----------------------------------------------
        self.spram = Up5kSPRAM(size=128 * KILOBYTE)
        self.bus.add_slave("psram", self.spram.bus, SoCRegion(origin=self.mem_map["sram"], size=128 * KILOBYTE))

        self.bus.add_region("rom", SoCRegion(
            origin = self.bus.regions["psram"].origin,
            size   = 32 * KILOBYTE,
            linker = True)
        )
        self.cpu.set_reset_address(self.bus.regions["rom"].origin)
        self.bus.add_region("sram", SoCRegion(
                origin = self.bus.regions["psram"].origin + 32 * KILOBYTE,
                size   = 64 * KILOBYTE,
                linker = True)
        )
        if not self.integrated_main_ram_size:
            self.bus.add_region("main_ram", SoCRegion(
                origin = self.bus.regions["psram"].origin + 96 * KILOBYTE,
                size   = 32 * KILOBYTE,
                linker = True)
            )

    # Miscellaneous Options --------------------------------------------------------------------------
    def _add_peripherals(self, opts):
        platform = self.platform

        if opts.soft_i2c:
            platform.add_extension(get_i2c_io())
            from litex.soc.cores.bitbang import I2CMaster
            self.add_module(name="i2c", module=I2CMaster(platform.request("i2cmaster")))

        if opts.hard_i2c:
        #TODO: Check if implementing custom name for i2c master is worthwhile
            platform.add_extension(get_i2c_io())
            if opts.i2c_interrupt:
                self.add_i2c_master(with_irq=True) #sends interrupt when rx_ready
            else:
                self.add_i2c_master()

        if opts.hard_spi:
            platform.add_extension(get_spi_master_io())
            self.add_spi_master()

        if opts.soft_spi:
            platform.add_extension(get_spi_master_io())
            from litex.soc.cores.bitbang import SPIMaster
            self.spi = SPIMaster(platform.request("spimaster"))

        if opts.SDcard:
            platform.add_extension(get_SDcard_io())
            self.add_sdcard()

    # Ethernet ---------------------------------------------------------------------------------------
    def _add_ethernet(self, opts):
        if opts.eth_mode is None:
            return
        spec = ETH_PHYS[opts.eth_phy]   # validated in GeneratorOpts

        # PHY. Its pads appear as eth_* (and eth_clocks_*) ports of the generated SoC module.
        self.ethphy = spec.make(self, self.platform, opts)

        # Hardware UDP/IP stack with Etherbone (Wishbone master). In hybrid mode (with_ethmac) the
        # MAC is shared with a software MAC for the CPU, which uses its own MAC/IP addresses.
        with_ethmac = (opts.eth_mode == "Etherbone+MAC")
        kwargs = dict(
            phy                     = self.ethphy,
            data_width              = spec.data_width,
            ip_address              = str(opts.eth_ip_address),
            mac_address             = opts.eth_mac_address,
            udp_port                = opts.eth_udp_port,
            with_timing_constraints = spec.timing_constraints,
            with_ethmac             = with_ethmac,
        )
        if with_ethmac:
            kwargs.update(
                ethmac_address   = opts.eth_cpu_mac_address,
                ethmac_local_ip  = str(opts.eth_cpu_local_ip),
                ethmac_remote_ip = str(opts.eth_cpu_remote_ip),
            )
        self.add_etherbone(**kwargs)

    # External modules -------------------------------------------------------------------------------
    def _add_external_modules(self, opts):
        platform = self.platform

        for mod in opts.modules():
            inst_name = mod.instance_name

            if mod.source is None:
                # No Verilog source: expose the ports at the top level and wire them to CSRs
                platform.add_extension(make_io(inst_name, mod.ports))
                CSRwrap = GenericCSR(self, mod.ports)
                self.add_module(name=inst_name, module=CSRwrap)
                for port in mod.ports.values():
                    connector    = "con_" + port['name']
                    io_portname  = inst_name + "_" + port['name']   #name of the generated external io
                    csr_wrapper  = getattr(self, inst_name)
                    if port['direction'] == "in":  #input of external module means output of SoC
                        self.comb += platform.request(io_portname).eq(getattr(csr_wrapper, connector))
                    else:                          #"out", checked in ExternalModule.from_dict
                        self.comb += getattr(csr_wrapper, connector).eq(platform.request(io_portname))
            else:
                CSRwrap = GenericVlogModuleCSR(
                    mod.parameters, mod.ports, platform, mod.module_name, inst_name, mod.source)
                self.add_module(name=inst_name, module=CSRwrap)
            """
            On the CSR interface: The way this is designed now, there are two distinct ways of connecting
            an external (Verilog) Module to the system:
            1. GenericCSR: This creates top-level ports connecting them to CSRs according to the data
                           direction. This is primarily designed for such cases where only some of a 
                           modules ports need to be connected to a CSR.
            #TODO: Rework method to be more flexible?
            2. GenericVlogModule: This creates an instance of the external Module within the BaseSoC.
                                  This is intended for modules that are entirely contained within the
                                  BaseSoC with no direct connection to the outside world.
            """

    # MMAP interfaces --------------------------------------------------------------------------------
    def _add_bus_interfaces(self, opts):
        platform = self.platform
        #Unless an external bus interface is used, these do nothing 
        standard   = opts.bus_standard
        data_width = opts.bus_data_width
        addr_width = opts.bus_address_width

        # MMAP Slave Interface ---------------------------------------------------------------------
        if opts.external_bus_slave_interface:
            s_bus = make_bus_interface(standard, data_width, addr_width)
            self.bus.add_master(name="mmap_bus_s", master=s_bus)
            platform.add_extension(s_bus.get_ios("mmap_bus_s"))
            wb_pads = platform.request("mmap_bus_s")
            self.comb += s_bus.connect_to_pads(wb_pads, mode="slave")

        # MMAP Master Interface --------------------------------------------------------------------
        if opts.external_bus_master_interface:
            m_bus = make_bus_interface(standard, data_width, addr_width)
            wb_region = SoCRegion(
                origin = opts.external_bus_region_origin,
                size   = opts.external_bus_region_size,
                cached = opts.external_bus_region_cached,
            )
            self.bus.add_slave(name="mmap_bus_m", slave=m_bus, region=wb_region)
            platform.add_extension(m_bus.get_ios("mmap_bus_m"))
            wb_pads = platform.request("mmap_bus_m")
            self.comb += m_bus.connect_to_pads(wb_pads, mode="master")

# Build --------------------------------------------------------------------------------------------

def copy_sources(builder):
    #Copy source of e.g. CPU hardware to output directory
    for filepath, language, library, *copy in builder.soc.platform.sources:
        source = filepath
        destination = builder.gateware_dir
        #make sure to only copy files that aren't already at destination
        if os.path.isdir(destination):
            destination = os.path.join(destination, os.path.basename(source))
        if not shutil._samefile(source, destination):
            shutil.copy(source, destination)

def parse_cli(argv=None):
    parser = argparse.ArgumentParser(description="Generate a standalone LiteX SoC from a YAML configuration.")
    parser.add_argument("config", nargs="?", default="configFile_soc.yaml",
                        help="YAML configuration file (default: %(default)s)")
    parser.add_argument("--set", dest="overrides", action="append", default=[], metavar="KEY=VALUE",
                        help="override a single top-level option of the config file, e.g. --set sys_clk_freq=100e6 "
                             "(can be given several times)")
    return parser.parse_args(argv)

def main(argv=None):
    cli = parse_cli(argv)
    try:
        cfg = load_config(cli.config, cli.overrides)
    except (ConfigError, OSError, yaml.YAMLError) as e:
        sys.exit(f"Error: {e}")

    # SoC. ConfigError here comes from checks that need LiteX, e.g. a PHY missing in the installed LiteEth.
    try:
        soc = LiteXSoCGenerator(cfg.gen, cfg.soc)
    except ConfigError as e:
        sys.exit(f"Error: {e}")

    # Build
    builder = Builder(soc, **cfg.builder)
    #TODO: Check if this is the best setting here...
    builder.build(build_name=cfg.gen.name, run=False, hierarchical=cfg.gen.hierarchical)

    copy_sources(builder)

    ##DEACTIVATED FOR TESTING !!!
    #For now: Clear build scripts from gateware_dir to avoid confusion 
    #for file in os.listdir(builder.gateware_dir):
    #    if not (file.endswith(".v") or file.endswith(".init")):
    #        path = os.path.join(builder.gateware_dir, file)
    #        os.remove(path)

if __name__ == "__main__":
    main()
