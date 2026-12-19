# 6. Triangle Node Firmware

Architecture for the PY32F003F18U6 on TriangleNode v2. How it gets built, stage by stage with webcam checks, is in [document 7](07_triangle_node_development_run.md).

## 6.1 What the node has to do

1. Drive 132 single-wire LEDs on 8 strings, continuously, without visible flicker.
2. Show more brightness resolution than the LEDs' 8 bits, because the jacket runs at a few percent of full scale where 8-bit steps are coarse.
3. Receive its 396-byte block at up to 3 Mbit/s while doing (1).
4. Change picture on the latch, together with every other node.
5. Measure its temperature and supply, protect itself, and report when asked.
6. Be discoverable and addressable with no per-unit programming.
7. Fail dark.

## 6.2 The chip

| Resource | Amount | Plan |
| :--- | :--- | :--- |
| Core | Cortex-M0+, 24 MHz from the internal oscillator (no crystal on the board). Whether any faster clock is available on this part is to be confirmed | Everything is budgeted at 24 MHz |
| Flash | 64 KB, 128-byte pages | Bootloader (if adopted) 4 KB, application, one settings page pair at the top |
| RAM | 8 KB | Budget in 6.6 |
| DMA | 3 channels | LED waveform out, USART receive, USART transmit. None spare |
| USART | USART1 on the RS-485 transceiver | 8x oversampling and auto-baud support to be confirmed in stage 1 |
| Timers | Advanced timer, general timers | LED bit clock, refresh scheduler, timeouts, oscillator discipline |
| ADC | Internal temperature sensor and internal reference | Temperature and supply voltage. No external analog inputs needed |
| Watchdog | Independent watchdog | On from the first stage that runs unattended |
| Pins | 8 string outputs on one port (through series resistors), USART TX/RX, driver enable, SWD, reset, BOOT0 | Exact port and pin names to be read from the schematic and datasheet at stage 0 and recorded in the firmware's board header |

## 6.3 Structure

```
            ┌────────────────────────── interrupt / DMA level ──────────────────────────┐
 RS-485 ──► │ USART RX DMA ─► packet receiver ─► staging buffer (396 B)                 │
            │                         │ latch                                           │
            │                         ▼                                                 │
            │                 display buffer (396 B)                                    │
            │                                                   timer ─► DMA ─► 8 pins  │ ──► LED strings
            └───────────────────────────────────────────────────────▲───────────────────┘
                                                                    │ waveform buffers
            ┌─────────────────────────── main loop ─────────────────┴───────────────────┐
            │ render: code ─► linear (table) ─► x scale ─► dither ─► bit planes         │
            │ housekeeping: ADC, thermal and current limits, oscillator trim, timeouts, │
            │               command handling, flash settings, watchdog                  │
            └───────────────────────────────────────────────────────────────────────────┘
```

Only two things run in interrupts: the packet receiver (short, bounded) and the LED refresh hand-over. All arithmetic runs in the main loop.

## 6.4 LED output engine

All 8 strings are sent in parallel: at each bit time, one byte holds that bit for all 8 strings. A full refresh is 17 LEDs x 24 bits = 408 bit times of 1.25 µs = 0.51 ms, plus the LEDs' reset gap.

Three ways to generate the waveform. The first development stages measure them and pick one.

| Method | How | For | Against |
| :--- | :--- | :--- | :--- |
| A. Three-sample DMA | A timer at 2.4 MHz triggers DMA writes of "all high", "data", "all low" to the port. Buffer is 1,224 bytes per refresh | CPU stays free and interruptible during a refresh | One DMA transfer every 10 CPU clocks at 24 MHz. May not be sustainable, and competes with USART DMA for the bus. Largest buffer |
| B. Three-event DMA | Timer compare events trigger writes to the set and clear registers: set all, clear the zeros, clear all. Buffer is 408 bytes | Smaller buffer, exact edge timing from the timer | Needs DMA requests from three timer events, which collides with the 3-channel limit unless the constant writes can be produced another way |
| C. Cycle-counted loop | A hand-timed assembly loop, 30 clocks per bit, interrupts masked for 0.51 ms | Certain to meet LED timing. No DMA channel used. 408-byte buffer | The CPU is blind for 0.51 ms per refresh. At 3 Mbit/s 150 bytes arrive in that time, so reception must be entirely DMA-driven and the packet header decision cannot wait for the CPU |

Expectation: A or B if the bus can keep up, otherwise C with a receive design that tolerates it (6.5). This is the first real engineering question of the project and it is answered by measurement with a logic analyser and the webcam, not by argument.

### Refresh rate and dithering: what is realistic

The November draft claimed 1,695 refreshes per second with a 16-bit sigma-delta computed every refresh. A cycle count says otherwise:

- Preparing one refresh means, for each of 396 colour channels: compute the dithered 8-bit value, then spread its 8 bits across 8 bit-plane bytes. Even at 40 to 80 clocks per channel that is 16,000 to 32,000 clocks, or 0.7 to 1.3 ms at 24 MHz, before any receive or housekeeping work.
- So a freshly computed dither on every refresh supports roughly 400 to 800 refreshes per second at best.

Two candidate designs, both to be measured:

| Design | Idea | Brightness resolution | CPU cost |
| :--- | :--- | :--- | :--- |
| D1. Sub-frame ring | When a new picture latches, compute K bit-plane buffers once (K = 4 or 8), each a different rounding of the 16-bit target. Refresh cycles through them with no per-refresh computation | 8 bits + log2(K): 10 or 11 bits | K x about 1 ms per video frame. Deterministic. Refresh rate limited only by the LED wire time, about 1,200 per second |
| D2. Running sigma-delta | Keep an error accumulator per channel and compute a new buffer every refresh | Up to 16 bits for static pictures, limited by refresh rate for moving ones | About 1 ms per refresh, so 400 to 800 refreshes per second |

D1 is the proposed default: its timing does not depend on picture content, it leaves most of the CPU for reception, and 10 to 11 bits is a large improvement at low brightness. D2 remains a selectable mode if the webcam shows it gives visibly smoother dark gradients.

Whatever the design, the firmware reports its achieved refresh rate in telemetry.

### Colour pipeline

`8-bit code` → table lookup → `16-bit linear` → multiply by `global scale x thermal factor x current-ceiling factor` → dither → `8-bit LED value`. The table is 256 entries of 16 bits in flash. Its curve is fixed in the dithering stage and published in the node model.

## 6.5 Receive path

- USART receive by DMA into a buffer, started by the idle-line interrupt.
- First 4 bytes: header. Decision: mine, broadcast, by-id, or ignore until next idle.
- `SLOT_DATA` for this slot: the remaining 398 bytes land directly in the staging buffer. CRC check afterwards in the main loop (about 10,000 clocks with a table, or the hardware CRC unit if its polynomial can be made to match).
- `LATCH`: handled in the interrupt because its timing is the visible one. Swap the staging and display buffers if the sequence numbers match, record the scale and poll fields, start the reply timer if polled.
- If LED method C is chosen, the header decision cannot rely on a timely interrupt. Fallback: receive every packet into a rolling buffer by DMA and find packet boundaries afterwards from the DMA position captured at each idle event, which needs the idle interrupt to be only late, never lost. This is the main reason to prefer methods A or B.
- Transmit: driver enable up, 2 mark characters, reply by DMA, driver enable down on transmit-complete.

Clock discipline: time each received `SLOT_DATA` (4,020 bit times) with a free-running timer and adjust the oscillator trim to keep the ratio at nominal. One trim step per frame at most, with hysteresis.

## 6.6 Memory budget (8,192 bytes)

| Item | Bytes |
| :--- | :-: |
| Staging buffer | 400 |
| Display buffer | 400 |
| Bit-plane buffers, D1 with K = 4 (408 each), method B or C | 1,632 |
| (method A instead: 1,224 per buffer, so K is limited to 2 to 3) | |
| Dither error state (D2 only) | 396 |
| Receive scratch, transmit buffer | 128 |
| Stack | 512 |
| Variables, settings shadow | 256 |
| **Total (B or C, D1, K = 4)** | **about 3,300** |

K = 8 fits with methods B or C (about 5,000 bytes total). The 16-bit linear values are not stored; they are recomputed from the 8-bit codes when planes are built.

## 6.7 Self-protection

| Protection | Behaviour |
| :--- | :--- |
| Current ceiling | Before building planes, sum the linear values, estimate current (5 mA per channel at full scale plus idle current), and scale the node down if it would exceed the ceiling. Default ceiling is conservative and stored in flash; the host can change it |
| Thermal derating | Read die temperature a few times per second. Scale linearly down between a warning threshold and a cutoff. Thresholds in flash |
| Supply | Measure the supply using the internal reference. Report minimum. Below a threshold, reduce brightness |
| Comms loss | No valid packet for the timeout: fade to black |
| Boot | LEDs off until the first valid latch. In the jig with no bus traffic, nothing lights unless a test is commanded over SWD |
| Watchdog | Kicked from the main loop only when both the refresh engine and the receive path are alive |
| Brown-out and reset cause | Recorded and reported in the next telemetry |

## 6.8 Settings in flash

One 128-byte page with a CRC and a counter, written alternately to two pages so a power cut during a write leaves the older copy valid: slot, chain index, configuration tag, current ceiling, thermal thresholds, oscillator trim hint, dither mode. Written only on explicit command, so flash wear is negligible.

## 6.9 Debug channel

Before RS-485 works, and alongside it afterwards, the firmware talks to the development host through the SWD probe: a small command and log channel in RAM that the probe reads and writes (SEGGER RTT or an equivalent memory mailbox with pyOCD). It carries test commands ("light LED 37 at code 10"), measurements (refresh rate, loop time, stack headroom, ADC readings), and error counters. It costs no pins and no UART.

## 6.10 Project setup

`TriangleNodeFirmware/` is a PlatformIO project.

| Item | Choice |
| :--- | :--- |
| Platform | `positron96/platform-py32f0` from GitHub, pinned to a commit. A small community platform; its only tested upload route is Black Magic Probe |
| Framework | The Puya SDK it packages (HAL and LL drivers). Firmware uses LL and direct register access in the hot paths |
| Board | `generic_py32f003x8` (64 KB flash, 8 KB RAM). The file previously said `x6`, which is the 32 KB part |
| Upload and debug | pyOCD with the Puya device pack through a CMSIS-DAP probe, wired in as a custom upload command; or Black Magic Probe; or J-Link with Puya's device files. Depends on the probe in the jig. **Open** |
| Fallback | If the community platform is a problem: the same sources build with plain `arm-none-eabi-gcc` and CMake against the Puya SDK. The source tree is laid out so that switch is mechanical |

**Not yet verified:** the PlatformIO package registry is not reachable from the cloud session this plan was written in, so the first build has not been run. Stage 1 of the development run starts by building an empty project on Anhad's machine.

## 6.11 Source layout (planned)

```
TriangleNodeFirmware/
├── platformio.ini
├── include/         board.h (pins, from the schematic), protocol constants (generated)
├── src/
│   ├── main.c       start-up, main loop
│   ├── leds/        waveform engine, plane builder, dither, colour table
│   ├── bus/         packet receiver, replies, commands, discovery
│   ├── sense/       ADC, temperature, supply, limits
│   ├── sys/         clock and trim, watchdog, settings, debug channel
│   └── test/        built-in patterns and test mode
└── test/            host-side unit tests for pure logic (dither, CRC, packet parser) run natively
```

Pure logic (dither, plane building, CRC, packet parsing, discovery hashing) is written so it also compiles on a PC, where it is unit-tested and compared bit-for-bit against the protocol vectors.
