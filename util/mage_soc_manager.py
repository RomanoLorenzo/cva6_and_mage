#!/usr/bin/env python3
# Copyright 2026 Politecnico di Torino.
# Solderpad Hardware License, Version 2.1, see LICENSE.md for details.
# SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
#
# File: mage_soc_manager.py
# Description: Automated attachment and detachment of Mage CGRA (DAE mode) to CVA6 SoC AXI bus.

import os
import sys
import re
import shutil
import argparse
from pathlib import Path

try:
    import hjson
except ImportError:
    hjson = None
    import json


# Sentinel comment delimiters
TAG_START_FMT = "// >>>>> MAGE_ATTACH_START: {tag} >>>>>"
TAG_END_FMT = "// <<<<< MAGE_ATTACH_END: {tag} <<<<<"
TAG_REGEX = re.compile(
    r"\n?[ \t]*// >>>>> MAGE_ATTACH_START: [A-Za-z0-9_]+ >>>>>.*?"
    r"// <<<<< MAGE_ATTACH_END: [A-Za-z0-9_]+ <<<<<[ \t]*",
    re.DOTALL,
)
ORIG_COMMENT_REGEX = re.compile(r"^[ \t]*// ORIG:[ \t]?(.*)$", re.MULTILINE)


class MageSoCManager:
    """Manages attaching and detaching Mage to the CVA6 SoC."""

    def __init__(self, root_dir=None, config_path=None):
        if root_dir is None:
            # Script is inside util/, so root is one directory up
            self.root_dir = Path(__file__).resolve().parent.parent
        else:
            self.root_dir = Path(root_dir).resolve()

        self.state_file = self.root_dir / ".mage_attached_cfg"
        self.backup_dir = self.root_dir / ".mage_soc_backup"

        # Target files in CVA6 SoC
        self.soc_pkg_path = self.root_dir / "corev_apu" / "tb" / "ariane_soc_pkg.sv"
        self.periph_path = self.root_dir / "corev_apu" / "tb" / "ariane_peripherals.sv"
        self.testharness_path = (
            self.root_dir / "corev_apu" / "tb" / "ariane_testharness.sv"
        )
        self.flist_core_path = self.root_dir / "core" / "Flist.cva6"
        self.target_files = [
            self.soc_pkg_path,
            self.periph_path,
            self.testharness_path,
            self.flist_core_path,
        ]

        # Flexible config resolution
        if config_path is not None:
            self.config_path = self._resolve_config_path(config_path)
        else:
            # Dynamic discovery:
            # 1. If currently attached, discover the attached config!
            attached_cfg = self.get_attached_config_path()
            if attached_cfg and attached_cfg.exists():
                self.config_path = attached_cfg
            else:
                # 2. Check generated config in sw/mage.h
                gen_cfg = self.get_generated_config_path()
                if gen_cfg and gen_cfg.exists():
                    self.config_path = gen_cfg
                else:
                    self.config_path = (
                        self.root_dir
                        / "ips"
                        / "Mage-and-Rogue"
                        / "config"
                        / "dae"
                        / "cfg_2x2_2x2_full.hjson"
                    )

    def _resolve_config_path(self, path):
        """Resolves a configuration path flexibly."""
        if path is None:
            return None
        p = Path(path)
        if p.is_absolute() and p.exists():
            return p

        candidates = [
            self.root_dir / p,
            self.root_dir / "ips" / "Mage-and-Rogue" / p,
            self.root_dir / "ips" / "Mage-and-Rogue" / "config" / "dae" / p,
            self.root_dir / "ips" / "Mage-and-Rogue" / "config" / "dae" / p.name,
        ]
        for c in candidates:
            if c.exists():
                return c.resolve()

        return (self.root_dir / p).resolve()

    def get_attached_config_path(self):
        """Returns Path to the currently attached config file, or None if detached."""
        if not self.is_attached():
            return None

        # 1. Check persistent state file
        if self.state_file.exists():
            try:
                with open(self.state_file, "r", encoding="utf-8") as f:
                    line = f.read().strip()
                if line:
                    resolved = self._resolve_config_path(line)
                    if resolved.exists():
                        return resolved
            except Exception:
                pass

        # 2. Check ariane_soc_pkg.sv sentinels
        if self.soc_pkg_path.exists():
            try:
                with open(self.soc_pkg_path, "r", encoding="utf-8") as f:
                    content = f.read()
                m = re.search(r"//\s*MAGE_ATTACHED_CONFIG:\s*(.+)", content)
                if m:
                    resolved = self._resolve_config_path(m.group(1).strip())
                    if resolved.exists():
                        return resolved
            except Exception:
                pass

        # 3. Fallback: check sw/mage.h if attached
        gen_cfg = self.get_generated_config_path()
        if gen_cfg and gen_cfg.exists():
            return gen_cfg

        return None

    def get_generated_config_path(self):
        """Returns Path to config used to generate ips/Mage-and-Rogue/sw/mage.h, or None."""
        mage_h = self.root_dir / "ips" / "Mage-and-Rogue" / "sw" / "mage.h"
        if not mage_h.exists():
            return None
        try:
            with open(mage_h, "r", encoding="utf-8") as f:
                content = f.read()
            m = re.search(r"//\s*MAGE_CFG_HJSON\s*=\s*(.+)", content)
            if not m:
                m = re.search(r'#define\s+MAGE_CFG_HJSON\s+"([^"]+)"', content)
            if m:
                resolved = self._resolve_config_path(m.group(1).strip())
                if resolved.exists():
                    return resolved
        except Exception:
            pass
        return None

    def _load_hjson(self, path):
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
        if hjson is not None:
            return hjson.loads(content)
        # Fallback: simple strip of single-line and multi-line comments
        no_single = re.sub(r"//.*$", "", content, flags=re.MULTILINE)
        no_multi = re.sub(r"/\*.*?\*/", "", no_single, flags=re.DOTALL)
        return json.loads(no_multi)

    def get_config_params(self):
        """Reads configuration and extracts relevant architectural parameters."""
        if not self.config_path.exists():
            raise FileNotFoundError(
                f"Mage configuration file not found: {self.config_path}"
            )

        cfg = self._load_hjson(self.config_path)

        dae_cgra = cfg.get("dae_cgra", 1)
        if dae_cgra != 1:
            raise ValueError(
                f"Configuration at {self.config_path} is not in DAE mode (dae_cgra={dae_cgra}). "
                "Only DAE mode is supported for AXI attachment."
            )

        dae_params = cfg.get("dae_params", {})
        n_age_tot = dae_params.get("n_age_tot", 4)
        num_words = dae_params.get("num_words", 1024)

        # SpM size in bytes (each word is 32-bit = 4 bytes)
        spm_bytes = n_age_tot * num_words * 4

        # AXI window reserved for SpM: 1MB standard window (0x100000)
        # or next power-of-2 if spm_bytes > 1MB
        data_window_bytes = max(0x100000, 1 << (spm_bytes - 1).bit_length())

        # Unified AXI window: SpM [0xF000_0000 .. +1MB) + CSR [0xF010_0000 .. +4KB)
        # Total Mage window = 2 MB (0x200000) when SpM <= 1MB
        mage_len = 2 * data_window_bytes

        return {
            "n_banks": n_age_tot,
            "num_words": num_words,
            "spm_bytes": spm_bytes,
            "data_window_bytes": data_window_bytes,
            "mage_base": 0xF0000000,
            "mage_len": mage_len,
            "ctrl_base": 0xF0100000,
            "ctrl_len": 0x1000,
            "data_base": 0xF0000000,
            "data_len": data_window_bytes,
            "idma_base": 0x60000000,
            "idma_len": 0x1000,
            "plic_irq_source": 7,
        }

    def is_attached(self):
        """Checks if Mage is currently attached to the SoC."""
        for p in self.target_files:
            if not p.exists():
                continue
            with open(p, "r", encoding="utf-8") as f:
                if "// >>>>> MAGE_ATTACH_START" in f.read():
                    return True
        return False

    def create_backup(self):
        """Creates backup of pristine SoC files."""
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        for target in self.target_files:
            if not target.exists():
                raise FileNotFoundError(f"Target SoC file not found: {target}")
            backup_file = self.backup_dir / target.name
            if not backup_file.exists():
                shutil.copy2(target, backup_file)

    def restore_backup(self):
        """Restores files from backup and removes backup dir."""
        if self.backup_dir.exists():
            for target in self.target_files:
                backup_file = self.backup_dir / target.name
                if backup_file.exists():
                    shutil.copy2(backup_file, target)
            shutil.rmtree(self.backup_dir, ignore_errors=True)

    def _strip_sentinels(self, content):
        """Removes injected sentinel blocks and restores original lines."""
        # Restore lines commented with '// ORIG: '
        def restore_orig(match):
            block = match.group(0)
            orig_lines = ORIG_COMMENT_REGEX.findall(block)
            if orig_lines:
                return "\n" + "\n".join(orig_lines) + "\n"
            return ""

        cleaned = TAG_REGEX.sub(restore_orig, content)
        # Remove leftover multiple empty lines
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned

    def attach(self):
        """Attaches Mage to CVA6 SoC files."""
        params = self.get_config_params()

        # If already attached, detach cleanly first to ensure idempotency
        if self.is_attached():
            print("[INFO] Mage is already attached. Detaching prior configuration first...")
            self.detach()

        print(f"[INFO] Backing up pristine SoC files to {self.backup_dir}...")
        self.create_backup()

        print("[INFO] Applying Mage attachment modifications:")
        print(f"       Configuration: {self.config_path.name}")
        print(f"       SpM: {params['n_banks']} banks x {params['num_words']} words = {params['spm_bytes'] / 1024:.1f} KB")
        print(f"       MageBase (Unified): 0x{params['mage_base']:08X} (Length: 0x{params['mage_len']:X})")
        print(f"         -> SpM Window: 0x{params['data_base']:08X} (0x{params['data_len']:X}), CSR Window: 0x{params['ctrl_base']:08X} (0x{params['ctrl_len']:X})")
        print(f"       IDMABase: 0x{params['idma_base']:08X} (Length: 0x{params['idma_len']:X})")
        print(f"       PLIC IRQ Source: {params['plic_irq_source']}")

        # 1. Modify ariane_soc_pkg.sv
        self._patch_soc_pkg(params)

        # 2. Modify ariane_peripherals.sv
        self._patch_peripherals(params)

        # 3. Modify ariane_testharness.sv
        self._patch_testharness(params)

        # 4. Modify core/Flist.cva6
        self._patch_flist(params)

        # 5. Record attached configuration in state file
        try:
            rel_cfg = str(self.config_path.relative_to(self.root_dir))
        except ValueError:
            rel_cfg = str(self.config_path)
        with open(self.state_file, "w", encoding="utf-8") as f:
            f.write(rel_cfg + "\n")

        print("[SUCCESS] Mage successfully attached to CVA6 SoC!")

    def detach(self):
        """Detaches Mage from CVA6 SoC files and restores pristine state."""
        if not self.is_attached() and not self.backup_dir.exists():
            print("[INFO] Mage is not currently attached. SoC is already clean.")
            if self.state_file.exists():
                try:
                    self.state_file.unlink()
                except OSError:
                    pass
            return

        print("[INFO] Detaching Mage and restoring SoC files to pristine state...")

        # Remove state file
        if self.state_file.exists():
            try:
                self.state_file.unlink()
            except OSError:
                pass

        # Restore from backup directory if available
        if self.backup_dir.exists():
            self.restore_backup()
        else:
            # Fallback: strip tags directly
            for target in self.target_files:
                if target.exists():
                    with open(target, "r", encoding="utf-8") as f:
                        content = f.read()
                    cleaned = self._strip_sentinels(content)
                    with open(target, "w", encoding="utf-8") as f:
                        f.write(cleaned)

        print("[SUCCESS] Mage detached. SoC files restored to original pristine state.")

    def _patch_soc_pkg(self, params):
        with open(self.soc_pkg_path, "r", encoding="utf-8") as f:
            content = f.read()

        # E. Config info sentinel at beginning of package
        pkg_target = re.search(r"(package\s+ariane_soc\s*;)", content)
        if pkg_target:
            try:
                rel_cfg = str(self.config_path.relative_to(self.root_dir))
            except ValueError:
                rel_cfg = str(self.config_path)
            info_inj = (
                f"{pkg_target.group(1)}\n"
                f"// >>>>> MAGE_ATTACH_START: CONFIG_INFO >>>>>\n"
                f"// MAGE_ATTACHED_CONFIG: {rel_cfg}\n"
                f"// <<<<< MAGE_ATTACH_END: CONFIG_INFO <<<<<\n"
            )
            content = content[:pkg_target.start()] + info_inj + content[pkg_target.end():]

        # A. Enum axi_slaves_t
        enum_target = re.search(r"(\bIDMA\s*=\s*10\s*)(\n\s*\}\s*axi_slaves_t;)", content)
        if not enum_target:
            raise RuntimeError("Could not find 'IDMA = 10' in ariane_soc_pkg.sv")
        enum_inj = (
            f"{enum_target.group(1)}\n"
            f"// >>>>> MAGE_ATTACH_START: SLAVES_ENUM >>>>>\n"
            f"    ,\n"
            f"    Mage = 11\n"
            f"// <<<<< MAGE_ATTACH_END: SLAVES_ENUM <<<<<"
            f"{enum_target.group(2)}"
        )
        content = content[:enum_target.start()] + enum_inj + content[enum_target.end():]

        # B. NB_PERIPHERALS
        nb_periph_target = re.search(r"(localparam\s+NB_PERIPHERALS\s*=\s*IDMA\s*\+\s*1\s*;)", content)
        if not nb_periph_target:
            raise RuntimeError("Could not find 'localparam NB_PERIPHERALS = IDMA + 1;' in ariane_soc_pkg.sv")
        nb_inj = (
            f"// >>>>> MAGE_ATTACH_START: NB_PERIPHERALS >>>>>\n"
            f"  localparam NB_PERIPHERALS = Mage + 1;\n"
            f"// ORIG: {nb_periph_target.group(1)}\n"
            f"// <<<<< MAGE_ATTACH_END: NB_PERIPHERALS <<<<<"
        )
        content = content[:nb_periph_target.start()] + nb_inj + content[nb_periph_target.end():]

        # C. Lengths
        idma_len_target = re.search(r"(localparam\s+logic\[63:0\]\s+IDMALength\s*=\s*64'h1000\s*;)", content)
        if not idma_len_target:
            raise RuntimeError("Could not find 'IDMALength' in ariane_soc_pkg.sv")
        len_inj = (
            f"{idma_len_target.group(1)}\n"
            f"// >>>>> MAGE_ATTACH_START: LENGTHS >>>>>\n"
            f"  localparam logic[63:0] MageLength = 64'h{params['mage_len']:X};\n"
            f"// <<<<< MAGE_ATTACH_END: LENGTHS <<<<<"
        )
        content = content[:idma_len_target.start()] + len_inj + content[idma_len_target.end():]

        # D. Base Addresses in soc_bus_start_t
        idma_base_target = re.search(r"(IDMABase\s*=\s*64'h6000_0000\s*,)", content)
        if not idma_base_target:
            raise RuntimeError("Could not find 'IDMABase' in ariane_soc_pkg.sv")
        base_inj = (
            f"{idma_base_target.group(1)}\n"
            f"// >>>>> MAGE_ATTACH_START: BASE_ADDRS >>>>>\n"
            f"    MageBase = 64'h{params['mage_base']:08X},\n"
            f"// <<<<< MAGE_ATTACH_END: BASE_ADDRS <<<<<"
        )
        content = content[:idma_base_target.start()] + base_inj + content[idma_base_target.end():]

        with open(self.soc_pkg_path, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"  [+] Patched {self.soc_pkg_path.relative_to(self.root_dir)}")

    def _patch_peripherals(self, params):
        with open(self.periph_path, "r", encoding="utf-8") as f:
            content = f.read()

        # A. Module port list: add mage_irq_i
        irq_o_target = re.search(r"(output\s+logic\s*\[1:0\]\s*irq_o\s*,)", content)
        if not irq_o_target:
            raise RuntimeError("Could not find 'output logic [1:0] irq_o,' in ariane_peripherals.sv")
        port_inj = (
            f"{irq_o_target.group(1)}\n"
            f"// >>>>> MAGE_ATTACH_START: PERIPH_PORT >>>>>\n"
            f"    input  logic       mage_irq_i      ,\n"
            f"// <<<<< MAGE_ATTACH_END: PERIPH_PORT <<<<<"
        )
        content = content[:irq_o_target.start()] + port_inj + content[irq_o_target.end():]

        # B. PLIC irq_sources mapping
        plic_irq_target = re.search(r"(assign\s+irq_sources\[ariane_soc::NumSources-1:7\]\s*=\s*'0\s*;)", content)
        if not plic_irq_target:
            raise RuntimeError("Could not find 'assign irq_sources[ariane_soc::NumSources-1:7] = '0;' in ariane_peripherals.sv")
        plic_inj = (
            f"// >>>>> MAGE_ATTACH_START: PLIC_IRQ >>>>>\n"
            f"    assign irq_sources[{params['plic_irq_source']}] = mage_irq_i;\n"
            f"    assign irq_sources[ariane_soc::NumSources-1:{params['plic_irq_source'] + 1}] = '0;\n"
            f"// ORIG: {plic_irq_target.group(1)}\n"
            f"// <<<<< MAGE_ATTACH_END: PLIC_IRQ <<<<<"
        )
        content = content[:plic_irq_target.start()] + plic_inj + content[plic_irq_target.end():]

        with open(self.periph_path, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"  [+] Patched {self.periph_path.relative_to(self.root_dir)}")

    def _patch_testharness(self, params):
        with open(self.testharness_path, "r", encoding="utf-8") as f:
            content = f.read()

        # A. addr_map rules
        dram_rule_target = re.search(
            r"('\{\s*idx:\s*ariane_soc::DRAM,\s*start_addr:\s*ariane_soc::DRAMBase,\s*end_addr:\s*ariane_soc::DRAMBase\s*\+\s*ariane_soc::DRAMLength\s*\}\s*)(\n\s*\};)",
            content,
        )
        if not dram_rule_target:
            raise RuntimeError("Could not find DRAM rule in addr_map in ariane_testharness.sv")
        rule_inj = (
            f"{dram_rule_target.group(1)}\n"
            f"// >>>>> MAGE_ATTACH_START: ADDR_MAP >>>>>\n"
            f"    ,\n"
            f"    '{{ idx: ariane_soc::Mage, start_addr: ariane_soc::MageBase, end_addr: ariane_soc::MageBase + ariane_soc::MageLength }}\n"
            f"// <<<<< MAGE_ATTACH_END: ADDR_MAP <<<<<"
            f"{dram_rule_target.group(2)}"
        )
        content = content[:dram_rule_target.start()] + rule_inj + content[dram_rule_target.end():]

        # B. IRQ connection in i_ariane_peripherals
        periph_irq_target = re.search(r"(\.irq_o\s*\(\s*irqs\s*\)\s*,)", content)
        if not periph_irq_target:
            raise RuntimeError("Could not find '.irq_o ( irqs ),' in ariane_testharness.sv")
        periph_inj = (
            f"{periph_irq_target.group(1)}\n"
            f"// >>>>> MAGE_ATTACH_START: PERIPH_IRQ_CONN >>>>>\n"
            f"    .mage_irq_i( mage_intr                    ),\n"
            f"// <<<<< MAGE_ATTACH_END: PERIPH_IRQ_CONN <<<<<"
        )
        content = content[:periph_irq_target.start()] + periph_inj + content[periph_irq_target.end():]

        # C. mage_axi_wrapper instance
        uart_bus_target = re.search(
            r"(uart_bus\s+#\s*\(\s*\.BAUD_RATE\s*\(\s*115200\s*\)\s*,\s*\.PARITY_EN\s*\(\s*0\s*\)\s*\)\s*i_uart_bus\s*\(\s*\.rx\s*\(\s*tx\s*\)\s*,\s*\.tx\s*\(\s*rx\s*\)\s*,\s*\.rx_en\s*\(\s*1'b1\s*\)\s*\)\s*;)",
            content,
        )
        if not uart_bus_target:
            raise RuntimeError("Could not find 'i_uart_bus' in ariane_testharness.sv")

        wrapper_inj = (
            f"{uart_bus_target.group(1)}\n\n"
            f"// >>>>> MAGE_ATTACH_START: MAGE_WRAPPER_INST >>>>>\n"
            f"  // ---------------\n"
            f"  // Mage CGRA (Unified Native AXI4)\n"
            f"  // ---------------\n"
            f"  ariane_axi_soc::req_slv_t  mage_req;\n"
            f"  ariane_axi_soc::resp_slv_t mage_resp;\n"
            f"  logic                      mage_intr;\n"
            f"  logic                      mage_stage_done;\n\n"
            f"  `AXI_ASSIGN_TO_REQ(mage_req, master[ariane_soc::Mage])\n"
            f"  `AXI_ASSIGN_FROM_RESP(master[ariane_soc::Mage], mage_resp)\n\n"
            f"  mage_axi_wrapper #(\n"
            f"    .AxiAddrWidth ( AXI_ADDRESS_WIDTH            ),\n"
            f"    .AxiDataWidth ( AXI_DATA_WIDTH               ),\n"
            f"    .AxiIdWidth   ( ariane_axi_soc::IdWidthSlave ),\n"
            f"    .AxiUserWidth ( AXI_USER_WIDTH               ),\n"
            f"    .MaxTrans     ( 4                            ),\n"
            f"    .axi_req_t    ( ariane_axi_soc::req_slv_t    ),\n"
            f"    .axi_rsp_t    ( ariane_axi_soc::resp_slv_t   )\n"
            f"  ) i_mage_axi_wrapper (\n"
            f"    .clk_i             ( clk_i           ),\n"
            f"    .rst_ni            ( ndmreset_n      ),\n"
            f"    .axi_req_i         ( mage_req        ),\n"
            f"    .axi_rsp_o         ( mage_resp       ),\n"
            f"    .mage_intr_o       ( mage_intr       ),\n"
            f"    .mage_stage_done_o ( mage_stage_done )\n"
            f"  );\n"
            f"// <<<<< MAGE_ATTACH_END: MAGE_WRAPPER_INST <<<<<"
        )
        content = content[:uart_bus_target.start()] + wrapper_inj + content[uart_bus_target.end():]

        # D. Wire mage_stage_done to PULP iDMA hardware trigger input
        idma_trig_target = re.search(r"(assign\s+idma_ext_trig\s*=\s*1'b0\s*;)", content)
        if not idma_trig_target:
            raise RuntimeError("Could not find 'assign idma_ext_trig = 1'b0;' in ariane_testharness.sv")
        trig_inj = (
            f"// >>>>> MAGE_ATTACH_START: IDMA_TRIG_CONN >>>>>\n"
            f"  assign idma_ext_trig = mage_stage_done;\n"
            f"// ORIG: {idma_trig_target.group(1)}\n"
            f"// <<<<< MAGE_ATTACH_END: IDMA_TRIG_CONN <<<<<"
        )
        content = content[:idma_trig_target.start()] + trig_inj + content[idma_trig_target.end():]

        with open(self.testharness_path, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"  [+] Patched {self.testharness_path.relative_to(self.root_dir)}")

    def _patch_flist(self, params):
        with open(self.flist_core_path, "r", encoding="utf-8") as f:
            content = f.read()

        flist_inj = (
            "\n// >>>>> MAGE_ATTACH_START: MAGE_FLIST >>>>>\n"
            "-F ${CVA6_REPO_DIR}/ips/Mage-and-Rogue/Flist.mage\n"
            "// <<<<< MAGE_ATTACH_END: MAGE_FLIST <<<<<\n"
        )
        content = content.rstrip() + "\n" + flist_inj

        with open(self.flist_core_path, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"  [+] Patched {self.flist_core_path.relative_to(self.root_dir)}")

    def status(self):
        """Displays current attachment status."""
        attached = self.is_attached()
        print(f"Mage Attachment Status: {'ATTACHED' if attached else 'DETACHED'}")
        if attached:
            try:
                attached_path = self.get_attached_config_path()
                if attached_path:
                    self.config_path = attached_path
                params = self.get_config_params()
                try:
                    rel_cfg = str(self.config_path.relative_to(self.root_dir))
                except ValueError:
                    rel_cfg = str(self.config_path)
                print(f"  Config: {self.config_path.name} ({rel_cfg})")
                print(f"  SpM Banks: {params['n_banks']}, Bank Size: {params['num_words']} words ({params['spm_bytes'] / 1024:.1f} KB total)")
                print(f"  Mage AXI: [0x{params['mage_base']:08X} - 0x{params['mage_base'] + params['mage_len']:08X}] (SpM @ 0x{params['data_base']:08X}, CSR @ 0x{params['ctrl_base']:08X})")
                print(f"  iDMA AXI: [0x{params['idma_base']:08X} - 0x{params['idma_base'] + params['idma_len']:08X}]")
                print(f"  PLIC IRQ: Line {params['plic_irq_source']}")

                # Check if Mage RTL/SW matches
                gen_path = self.get_generated_config_path()
                if gen_path:
                    if gen_path.name == self.config_path.name:
                        print(f"  Mage SW/RTL Config: {gen_path.name} (MATCH)")
                    else:
                        print(f"  Mage SW/RTL Config: {gen_path.name} (WARNING: DESYNC! SoC has {self.config_path.name})")
                else:
                    print("  Mage SW/RTL Config: (Could not determine from sw/mage.h)")
            except Exception as e:
                print(f"  (Could not read config details: {e})")
        else:
            gen_path = self.get_generated_config_path()
            if gen_path:
                print(f"  Last Generated SW/RTL: {gen_path.name}")
        print(f"  Backup directory present: {'YES' if self.backup_dir.exists() else 'NO'}")

