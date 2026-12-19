# LEDJacket Firmware and Gateware

Everything that runs on the jacket's own electronics: the FPGA gateware and the supervisor MCU firmware in the central controller, and the firmware in every triangle node. Also the protocol specifications that tie the phone, the FPGA and the nodes together.

**Status, December 2026: planning and project setup only. No firmware or gateware has been written.**

## Start here

| # | Document | What it covers |
| :-: | :--- | :--- |
| 1 | [System and data flow](docs/01_system_and_data_flow.md) | Who does what, end to end, and the hardware facts everything is built on |
| 2 | [USB link protocol](docs/02_protocol_usb.md) | Phone or laptop to FPGA |
| 3 | [RS-485 node bus protocol](docs/03_protocol_rs485.md) | FPGA to triangle nodes: frames, latch, telemetry, discovery |
| 4 | [FPGA architecture](docs/04_fpga_architecture.md) | Gateware blocks, clocks, buffering, resources |
| 5 | [FPGA environment](docs/05_fpga_environment.md) | The open-source Lattice toolchain, the project, how to build, simulate and flash |
| 6 | [Triangle node firmware](docs/06_triangle_node_firmware.md) | Architecture and budgets on the PY32F003 |
| 7 | [Triangle node development run](docs/07_triangle_node_development_run.md) | The autonomous, webcam-checked, feature-by-feature plan |
| 8 | [Central controller MCU](docs/08_central_controller_mcu.md) | STM32G474 supervisor: power, protection, link to the FPGA |
| 9 | [Autonomous development approach](docs/09_autonomous_development.md) | The same build, flash, observe, decide loop applied to the FPGA, the MCU and the app |
| 10 | [Open questions and hardware observations](docs/10_open_questions.md) | Decisions for Anhad, and things noticed in the schematics that affect firmware |

The app-side plan (visualization engine, packer, jacket configuration) is in the `LEDJacket_App` repository under `docs/`. The two protocol documents here are the authoritative ones.

## Repository layout

```
LEDJacket_FW/
├── docs/                       planning documents (above)
│   └── superseded/             the November 2026 drafts, kept for reference only
├── CentralControllerFPGA/      ECP5 gateware project (yosys + nextpnr-ecp5)
│   ├── constraints/            pin constraints and port table, generated from the KiCad boards
│   ├── rtl/                    (empty) gateware sources
│   ├── sim/                    (empty) cocotb testbenches and bus models
│   └── Makefile                build, simulate, program
├── CentralControllerFirmware/  STM32G474 supervisor (existing STM32CubeMX project)
├── TriangleNodeFirmware/       PY32F003 node firmware (PlatformIO project)
├── rig/                        host-side test rig tooling for the development runs
└── tools/
    ├── setup_env.sh            installs the pinned toolchain into .tools/
    └── gen_fpga_constraints.py regenerates constraints/ from the KiCad boards
```

## Quick start

```
./tools/setup_env.sh        # once: FPGA tools, PlatformIO, pyOCD, cocotb, OpenCV
. .tools/env.sh             # every shell
make -C CentralControllerFPGA help
```

See [FPGA environment](docs/05_fpga_environment.md) for Windows and for what has and has not been verified.

## About `docs/superseded/`

The documents there were generated in November 2026 before the central controller hardware was finished. They describe 70 chains, a different controller MCU and a different buck converter, and several timing claims in them do not survive a cycle count. They are kept because some ideas carry over (the phone does all pixel reordering; the FPGA is a router). Do not treat them as the design.
