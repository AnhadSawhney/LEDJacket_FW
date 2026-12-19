# 5. FPGA Development Environment

All open source. No Lattice Diamond, no licence.

## 5.1 Tools

| Tool | Role | Pinned version |
| :--- | :--- | :--- |
| yosys | Synthesis | OSS CAD Suite 2026-12-18 (yosys 0.72) |
| nextpnr-ecp5 | Place and route | same (nextpnr 0.11) |
| Project Trellis (`ecppack`) | Bitstream generation | same |
| openFPGALoader | Programming over the FT2232H channel B, or an external JTAG adapter | same (1.2.0) |
| Verilator, Icarus Verilog | Simulation | same |
| cocotb, pytest | Testbenches in Python | pip, in the project virtual environment |
| GTKWave or Surfer | Waveform viewing on a desktop | separate install |

They all come from one download, the YosysHQ OSS CAD Suite, so Linux and Windows use identical versions.

## 5.2 Setting up

**Linux (and the cloud sessions agents run in):**

```
./tools/setup_env.sh
. .tools/env.sh
```

The script downloads the pinned OSS CAD Suite into `.tools/` (about 2.3 GB unpacked), creates a Python virtual environment with PlatformIO, pyOCD, cocotb, pytest, NumPy, OpenCV and pyserial, and writes `.tools/env.sh`.

**Windows (Anhad's ThinkPad, where the hardware is):**

1. Download `oss-cad-suite-windows-x64-20261218.exe` from the YosysHQ `oss-cad-suite-build` releases page and run it; it self-extracts.
2. In a terminal run `oss-cad-suite\environment.bat` (or `environment.ps1`).
3. Install Python 3 and run `pip install platformio pyocd cocotb pytest numpy opencv-python pyserial`.
4. USB driver for programming: openFPGALoader talks to the FT2232H through libusb, so channel B needs the WinUSB driver (installed with Zadig). Channel A must keep whichever driver the host application uses for the FIFO. Decide this once and document the result here. **Not yet tried.**

`make` on Windows comes with the suite's environment, or use WSL.

## 5.3 What has been verified, and what has not

| Check | Result |
| :--- | :--- |
| `tools/setup_env.sh` runs clean on Ubuntu 24.04 | Yes, 2026-12-19 |
| yosys, nextpnr-ecp5, ecppack produce a bitstream for LFE5U-45F in the CABGA381 package, speed grade 6 | Yes. A throwaway design using all 106 constrained pins placed, routed, met 60 MHz with large margin and packed to a 1 MB bitstream. The design was not kept |
| `constraints/central_controller.lpf` is accepted by nextpnr (every ball exists, no conflicts) | Yes |
| The port table is consistent (80 ports, 80 distinct FPGA balls, 80 shift-register outputs, nothing missing) | Yes, against the board files as of 2026-12-18 |
| cocotb simulation | Tools installed; no testbench exists yet |
| Programming real hardware | Not possible from the cloud. First hardware stage |
| Windows setup | Not tried |

## 5.4 The project

```
CentralControllerFPGA/
├── Makefile
├── constraints/
│   ├── central_controller.lpf   generated: pin locations and I/O types
│   └── port_table.csv           generated: port label, chain index, FPGA ball, receive-select bit
├── rtl/                         empty until development starts
└── sim/                         empty until development starts
```

Make targets:

| Target | Does |
| :--- | :--- |
| `make help` | Lists targets and tool versions |
| `make constraints` | Regenerates `constraints/` from the KiCad boards (`PCB=<path to LEDJacket_PCB>`, `PINMAP=<path to RS485_PORT_FPGA_PINMAP.md>`) |
| `make` | Synthesis, place and route, bitstream into `build/` |
| `make sim` | Runs every cocotb test |
| `make prog` | Loads the bitstream into the FPGA's RAM (lost at power-off) |
| `make flash` | Writes the bitstream to the module's SPI flash |
| `make clean` | Removes `build/` |

Device settings: `--45k --package CABGA381 --speed 6`.

## 5.5 Constraints are generated, not written

`tools/gen_fpga_constraints.py` reads the two controller board files and the port pin map and writes both constraint files. It takes the FPGA ball of every net from the Colorlight module footprint's pin names, and walks the 74HC595 chain from the FPGA's serial data pin across both boards to find each port's receive-enable bit.

- Re-run it whenever either board changes. The mezzanine's data pins and shift-register outputs were being reassigned during routing in December 2026, and the firmware is where those reassignments get absorbed. With the generator, absorbing them is one command.
- It fails loudly if a port's data line is not on an FPGA pin, if a receive-enable is not on a shift-register output, or if two ports share a ball.
- The port label to net mapping currently comes from the pin map document in the parent repository. If that document falls behind the boards, the generator should be changed to derive labels from connector positions instead.

Signals not on the carrier boards (the module's own oscillator, SDRAM, SPI flash, LED, Ethernet PHY) are not in the generated file. Add the oscillator pin from the Colorlight i9 v7.2 pinout before the first real build.

## 5.6 Programming and debug access

| Path | Use |
| :--- | :--- |
| FT2232H channel B, wired to the FPGA's JTAG on the controller | Normal route: `openFPGALoader` with the generic FT2232 cable setting. One USB cable carries both video (channel A) and programming (channel B) |
| The Colorlight module's own JTAG pads with an external adapter | Fallback if channel B is unavailable |
| Module on a bare SODIMM breakout, before the controller board exists | Gateware bring-up of everything except the RS-485 side |

Things to confirm on first contact with hardware: that the FT2232H EEPROM is programmed for FIFO on channel A and MPSSE on channel B (it ships blank; `ftdi_eeprom` or FT_PROG writes it), and the Windows driver arrangement in 5.2.

## 5.7 Conventions

- Plain synthesisable Verilog-2005 plus the SystemVerilog subset yosys accepts. No vendor primitives except the PLL and I/O cells, isolated in `top.v`.
- One clock per module, explicit clock-domain-crossing modules only.
- Every module has a cocotb test before it is used on hardware.
- Constants and tables come from generated files; nothing protocol-related is typed into RTL by hand.
- Each build embeds the git revision so `HELLO_REPLY` can report exactly what is running.
