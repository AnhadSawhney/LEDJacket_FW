#!/usr/bin/env python3
"""Generate FPGA pin constraints and the RS-485 port table from the KiCad boards.

Usage:
  gen_fpga_constraints.py <LEDJacket_PCB dir> <RS485_PORT_FPGA_PINMAP.md> <output dir>

Reads (never writes) the board files. Outputs:
  central_controller.lpf   pin locations for nextpnr-ecp5
  port_table.csv           port label, chain index, data net, FPGA ball, receive-enable shift position

Sources of truth:
  - FPGA ball of every net: pad nets and pin functions of the Colorlight i9 footprint (U28) on the main board.
  - Receive-enable shift register order: the 74HC595 chains on both boards.
  - Port label to data net: the pin map document (which follows connector positions).
Re-run whenever either board changes.
"""
import csv, re, sys
from pathlib import Path


def footprints(text):
    i = 0
    while True:
        i = text.find('(footprint "', i)
        if i < 0:
            return
        depth, j = 0, i
        while True:
            c = text[j]
            if c == '(':
                depth += 1
            elif c == ')':
                depth -= 1
                if depth == 0:
                    break
            elif c == '"':
                j += 1
                while text[j] != '"':
                    if text[j] == '\\':
                        j += 1
                    j += 1
            j += 1
        yield text[i:j + 1]
        i = j


def load_board(path):
    parts = {}
    for fp in footprints(Path(path).read_text()):
        ref = re.search(r'\(property "Reference" "([^"]+)"', fp)
        val = re.search(r'\(property "Value" "([^"]+)"', fp)
        pads = {}
        for pm in re.finditer(r'\(pad "([^"]*)"(.*?)(?=\(pad "|\Z)', fp, re.S):
            net = re.search(r'\(net (?:\d+ )?"([^"]*)"', pm.group(2))
            fn = re.search(r'\(pinfunction "([^"]*)"', pm.group(2))
            if net:
                pads[pm.group(1)] = (net.group(1), fn.group(1) if fn else '')
        if ref:
            parts[ref.group(1)] = {'value': val.group(1) if val else '', 'pads': pads}
    return parts


# 74HC595 (DHVQFN16): serial in 14, serial out 9, QA 15, QB..QH 1..7
SR_OUT_PINS = ['15', '1', '2', '3', '4', '5', '6', '7']


def sr_chain(parts, first_net):
    """Follow serial data from first_net through cascaded 595s. Returns (RE net list in shift position order, last cascade net)."""
    srs = {r: p for r, p in parts.items() if '595' in p['value']}
    order, net = [], first_net
    while True:
        nxt = [r for r, p in srs.items() if p['pads'].get('14', ('',))[0] == net and r not in [o[0] for o in order]]
        if not nxt:
            break
        r = nxt[0]
        order.append((r, [srs[r]['pads'].get(pin, ('',))[0] for pin in SR_OUT_PINS]))
        net = srs[r]['pads'].get('9', ('',))[0]
    return order, net


def main():
    pcb_dir, pinmap, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    main_b = load_board(pcb_dir / 'CentralController' / 'CentralController.kicad_pcb')
    mezz_b = load_board(pcb_dir / 'CentralControllerMezzanine' / 'CentralControllerMezzanine.kicad_pcb')

    fpga = next(p for p in main_b.values() if p['value'].startswith('Colorlight_i9') and len(p['pads']) > 150)
    ball_of = {}
    for pad, (net, fn) in fpga['pads'].items():
        m = re.match(r'(?:NC/)?IO_([A-Z]+\d+)_\d+$', fn) or re.match(r'(?:NC\{slash\})?IO_([A-Z]+\d+)$', fn)
        if m and net and not net.startswith('unconnected'):
            ball_of[net] = (m.group(1), int(pad))

    # receive-enable shift chain: main board first, then mezzanine
    chain_main, tail = sr_chain(main_b, '/RE_SR_DATA')
    chain_mezz, _ = sr_chain(mezz_b, tail)
    re_pos, pos = {}, 0
    for board, chain in (('main', chain_main), ('mezz', chain_mezz)):
        for ref, outs in chain:
            for q, net in enumerate(outs):
                re_pos[(board, net)] = (pos, f'{board}:{ref}.Q{"ABCDEFGH"[q]}')
                pos += 1
    sr_bits = pos

    # port rows from the pin map document
    rows = []
    for line in pinmap.read_text().splitlines():
        m = re.match(r'\| \*\*([ABC]\d+)\*\* \|', line)
        if not m:
            continue
        cols = [c.strip().strip('`*') for c in line.strip('|').split('|')]
        port = m.group(1)
        board = 'main' if port[0] == 'A' else 'mezz'
        di = [c for c in cols if re.fullmatch(r'/DI_\d+', c)][-1]          # last DI column is the main-board net
        ren = re.search(r'/RE_N_\d+', line).group(0)
        de = re.search(r'/DE_(MAIN|MEZZ)_\d+', line).group(0)
        rows.append({'port': port, 'board': board, 'di_net': di, 're_net': ren, 'de_net': de})
    rows.sort(key=lambda r: ('ABC'.index(r['port'][0]), int(r['port'][1:])))

    problems = []
    for idx, r in enumerate(rows):
        r['chain_index'] = idx
        b = ball_of.get(r['di_net'])
        r['fpga_ball'], r['sodimm_pin'] = b if b else ('', '')
        if not b:
            problems.append(f"{r['port']}: {r['di_net']} not on an FPGA pin")
        p = re_pos.get((r['board'], r['re_net']))
        r['re_shift_pos'], r['re_shift_out'] = p if p else ('', '')
        if not p:
            problems.append(f"{r['port']}: {r['re_net']} not on a shift register output")

    with open(out / 'port_table.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['chain_index', 'port', 'board', 'di_net', 'fpga_ball', 'sodimm_pin',
                                          'de_net', 're_net', 're_shift_pos', 're_shift_out'])
        w.writeheader()
        w.writerows(rows)

    single = {
        'ft_clk': '/FT_CLKOUT', 'ft_rxf_n': '/FT_RXF_N', 'ft_txe_n': '/FT_TXE_N', 'ft_rd_n': '/FT_RD_N',
        'ft_wr_n': '/FT_WR_N', 'ft_oe_n': '/FT_OE_N', 'ft_siwu_n': '/FT_SIWU_N',
        'led_de': '/GLOBAL_LED_DE_FPGA', 'led_ro': '/RO_3.3V',
        're_sr_data': '/RE_SR_DATA', 're_sr_clk': '/RE_SR_CLK_FPGA', 're_sr_latch': '/RE_SR_LATCH_FPGA',
        're_sr_oe_n': '/RE_SR_OE',
        'mcu_spi_sck': '/MCU_FPGA_SPI_SCK', 'mcu_spi_mosi': '/MCU_FPGA_SPI_MOSI',
        'mcu_spi_miso': '/MCU_FPGA_SPI_MISO', 'mcu_spi_cs_n': '/MCU_FPGA_SPI_CS_N', 'mcu_int': '/FPGA_INT',
    }
    lines = ['# GENERATED by tools/gen_fpga_constraints.py from the KiCad boards. Do not edit by hand.',
             '# Device: LFE5U-45F-6BG381C on the Colorlight i9 module. Carrier I/O is 3.3 V LVCMOS.',
             f'# Receive-enable shift chain length: {sr_bits} bits. See port_table.csv for bit positions.',
             '', 'BLOCK RESETPATHS;', 'BLOCK ASYNCPATHS;', '']

    def pin(sig, net, extra=''):
        if net not in ball_of:
            problems.append(f'{sig}: {net} not on an FPGA pin')
            return
        ball, sod = ball_of[net]
        lines.append(f'LOCATE COMP "{sig}" SITE "{ball}";   # {net}, module pin {sod}')
        lines.append(f'IOBUF PORT "{sig}" IO_TYPE=LVCMOS33{extra};')

    for sig, net in single.items():
        pin(sig, net)
    for i in range(8):
        pin(f'ft_d[{i}]', f'/FT_D{i}')
    lines += ['', 'FREQUENCY PORT "ft_clk" 60 MHZ;', '', '# RS-485 data lines, indexed by chain index (port_table.csv)']
    for r in rows:
        if r['fpga_ball']:
            lines.append(f'LOCATE COMP "chain_tx[{r["chain_index"]}]" SITE "{r["fpga_ball"]}";   # {r["port"]} {r["di_net"]}')
            lines.append(f'IOBUF PORT "chain_tx[{r["chain_index"]}]" IO_TYPE=LVCMOS33 DRIVE=4;')
    lines += ['', '# On-module resources (oscillator, SDRAM, flash, Ethernet PHYs, LED) are NOT listed here.',
              '# They must be added from the Colorlight i9 v7.2 module pinout before those blocks are used.', '']
    (out / 'central_controller.lpf').write_text('\n'.join(lines))

    balls = [r['fpga_ball'] for r in rows if r['fpga_ball']]
    if len(set(balls)) != len(balls):
        problems.append('duplicate FPGA balls among data lines')
    print(f'{len(rows)} ports, {sr_bits} shift bits, {len(problems)} problems')
    for p in problems:
        print('  PROBLEM:', p)
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
