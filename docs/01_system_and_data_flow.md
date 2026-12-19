# 1. System and Data Flow

## 1.1 The chain from phone to LED

```
 PHONE / LAPTOP                CENTRAL CONTROLLER                              JACKET
┌──────────────┐  USB HS   ┌──────────┐ 8-bit  ┌───────────────┐ 80 x RS-485 ┌──────────────┐
│ render, map, │──────────►│ FT2232H  │──FIFO─►│  ECP5 FPGA    │────────────►│ TriangleNode │─► 132 LEDs
│ power-shape, │◄──────────│ (bridge) │◄───────│  (router)     │◄──shared────│  PY32F003    │
│ pack         │ telemetry └──────────┘        └───────▲───────┘   receive   └──────────────┘
└──────────────┘                                       │ SPI + interrupt        x up to ~850
                                               ┌───────┴───────┐
                                               │ STM32G474     │── USB-PD, buck, protection,
                                               │ (supervisor)  │   current and voltage sensing,
                                               └───────────────┘   torso IMU, auxiliary bus
```

## 1.2 Division of labour

The guiding rule: **put work where it is cheapest, and keep every stage as dumb as it can be.**

| Stage | Does | Does not |
| :--- | :--- | :--- |
| Phone | Rendering, mapping, brightness and power shaping, gamma, all pixel reordering (chain interleave, slot order, string order, colour order), commissioning logic, telemetry display | Anything timing-critical at the microsecond level |
| FPGA | Moves bytes from USB to 80 UARTs in parallel with exact timing, adds per-packet headers and checksums, issues the latch, captures one reply at a time, enforces the hard brightness scale and the watchdog | Pixel reordering, decompression, colour math, discovery policy |
| Supervisor MCU | Power negotiation, supply sequencing, current and thermal protection, reports to the FPGA | Anything in the video path |
| Triangle node | Receives its own block, latches on command, expands 8-bit codes to linear light, temporal dithering, drives 8 LED strings, measures temperature and supply, protects itself, answers when asked | Knowing anything about the picture or the rest of the jacket |

Commissioning (discovering nodes, working out their order, assigning positions) is deliberately host-driven. The FPGA offers one primitive, "send this packet on chain c, then listen for T microseconds and return what you heard". Discovery algorithms can then be changed in host software without touching gateware.

## 1.3 Hardware facts (from the KiCad boards, December 2026)

### Triangle node

| Item | Value |
| :--- | :--- |
| MCU | PY32F003F18U6: Cortex-M0+, 64 KB flash, 8 KB RAM, internal RC oscillator only (no crystal fitted), powered from +5 V |
| LEDs | 132 x TZ-H1010 on 8 strings (17, 17, 16, 16 per triangle), each string from one MCU pin through a series resistor. Single-wire 800 kbit/s protocol, green-red-blue order, most significant bit first, 256 levels, 5 mA per colour |
| Bus | SN65176B transceiver. Driver enable and receiver enable are tied together to one MCU pin with a 10 kΩ pull-down, so a node listens unless it is transmitting |
| Bus wiring | Two Pico-Lock connectors wired straight through (with the A/B crossover the cable needs). A node is a tap on a shared bus, not a repeater. There is a do-not-populate footprint for a 120 Ω terminator on each node |
| Debug | Tag-Connect TC2030: SWD, reset, BOOT0 |

### Central controller

| Item | Value |
| :--- | :--- |
| FPGA | Lattice ECP5 LFE5U-45F on a Colorlight i9 module, which also carries SDRAM, SPI flash, an oscillator and two Ethernet PHYs |
| Display ports | 80: `A1-A24` on the main board, `B1-B28` and `C1-C28` on the mezzanine. One FPGA output per port to its own SN65176B |
| Driver enable | One FPGA output, buffered to all 80 transceivers. All ports transmit or all are released together |
| Receive | All 80 receiver outputs share one line into the FPGA. Each transceiver's receiver enable comes from an 80-bit chain of 74HC595 shift registers driven by the FPGA (data, clock, latch, output enable). Exactly one receiver may be enabled at a time |
| USB data | FT2232H channel A as an 8-bit synchronous FIFO (8 data, clock out, RXF, TXE, RD, WR, OE, SIWU), with a configuration EEPROM |
| FPGA to MCU | SPI (the MCU is master: clock, MOSI, MISO, chip select) plus one interrupt line |
| Supervisor | STM32G474: USB-PD on the power port, enables for the LED buck and system buck, a DAC output into the buck feedback, ADC inputs for LED current, LED rail, input voltages, I2C, torso IMU, auxiliary RS-485 bus (`X1-X5`), USB full-speed on the power port |
| Ethernet | One of the module's PHYs is wired to an RJ45. Unused in this plan |

The generated file `CentralControllerFPGA/constraints/port_table.csv` lists, for each of the 80 ports: its label, chain index, data net, FPGA ball, and position in the receive-enable shift chain.

## 1.4 End-to-end timing of one frame

At 3 Mbit/s with a 13-node chain (the planned worst case):

| Step | Duration | Notes |
| :--- | :--- | :--- |
| Phone packs and writes the frame to USB | 1 to 12 ms | 337 kB at full build. Overlaps the next steps |
| FPGA forwards slot by slot as data arrives | 17.5 ms for 13 slots | 404 byte-times per slot |
| FPGA sends the latch on all chains at once | 0.04 ms | All nodes swap to the new picture together |
| One node answers a telemetry poll | about 0.2 ms | Driver released, reply captured, driver re-enabled |
| **Frame period** | **about 17.8 ms, 56 frames per second** | Set by the longest chain and the baud rate |

At lower baud rates the frame rate falls in proportion (2 Mbit/s: about 37 per second; 1.5 Mbit/s: about 28). The achievable baud rate is one of the first things the node development run measures.

## 1.5 Brightness and protection layers

The power arithmetic is unforgiving: a node at full white draws about 2 A, which is the whole port fuse, and the 60 A buck supports about 3.6 % of full white across a full jacket.

| Layer | Where | Acts on | Speed |
| :-: | :--- | :--- | :--- |
| 1 | Phone | Shapes the picture to per-chain and total current budgets | Per frame, graceful |
| 2 | FPGA | A global scale byte sent with every latch. Lowered by the supervisor's requests or by a watchdog | Per frame |
| 3 | Node | Caps its own estimated current to a configured ceiling, and derates on its own temperature | Per frame, independent of everything upstream |
| 4 | Supervisor | Measures real LED current and rail voltage; asks the FPGA to lower the scale; as a last resort disables the LED buck | Milliseconds |
| 5 | Hardware | PTC fuse per port, converter current limit | Slow, last resort |

Layer 3 is new in this plan. A node knows the codes it is about to display, so it can estimate its own current and refuse to exceed a limit even if every upstream layer is wrong. That makes a single misbehaving sender unable to trip a fuse.

## 1.6 Design principles

1. **One source of truth per fact.** Pin assignments come from the KiCad boards by script. Protocol constants live in one machine-readable file shared by gateware, node firmware, the host tools and the app. Nothing is retyped.
2. **Every layer is testable alone.** Each has a software model: a node bus model for the FPGA testbench, an FPGA model for the app, a host-side controller emulator for the node.
3. **Fail dark.** Loss of data, a bad checksum, a reset, or a fault at any layer ends with LEDs off or holding the last good frame at reduced brightness. Never random data, never full brightness.
4. **Measure, then fix the number.** Baud rate, LED refresh rate, dithering depth and buffer thresholds are parameters with planned measurements, not constants chosen on paper.
5. **Version everything that crosses a boundary.** Protocol version, node firmware version and hardware revision are exchanged at start-up.
