# 4. FPGA Architecture

Target: Lattice ECP5 LFE5U-45F (about 44,000 LUTs, 108 block RAMs of 18 kbit, about 243 kB in total) on the Colorlight i9 module. Language: Verilog/SystemVerilog as supported by yosys. No vendor IP.

The FPGA's job is narrow: route bytes from USB to 80 UARTs with exact timing, run the half-duplex reply window, and act as the meeting point for the supervisor MCU. Policy lives in the host.

## 4.1 Block diagram

```
            60 MHz domain (clock from FT2232H, only present when a host is connected)
          ┌───────────────────────────────┐
 FT2232H ◄┤ ft245 interface               │
  8 bit   │  read when RXF, write when TXE│
          └──────┬───────────────▲────────┘
                 │ rx async FIFO │ tx async FIFO
 ════════════════╪═══════════════╪══════════════════ clock domain crossing ═════════════
                 ▼               │          system domain (PLL from module oscillator)
          ┌──────────────┐  ┌────┴─────────┐
          │ message      │  │ message      │◄── status, events, replies, telemetry
          │ parser       │  │ builder      │
          └──┬───┬───┬───┘  └──────────────┘
   control   │   │   │ frame payload
   registers ◄───┘   ▼
          │     ┌──────────────┐      ┌───────────────────────────────────────────┐
          │     │ frame FIFO   │─────►│ bus engine                                │
          │     │ (block RAM)  │      │  sequencer: slot groups, latch, windows   │
          │     └──────────────┘      │  80 x transmit slice (shift reg + CRC)    │──► chain_tx[79:0]
          │                           │  1 x receive UART + capture               │◄── led_ro
          ├──────────────────────────►│  driver-enable and receive-select control │──► led_de, 595 chain
          │                           └───────────────────────────────────────────┘
          │     ┌──────────────┐      ┌──────────────┐
          └────►│ poll         │      │ MCU link     │◄──► SPI slave + interrupt to STM32
                │ scheduler    │      │ (registers)  │
                └──────────────┘      └──────────────┘
                ┌──────────────────────────────────────┐
                │ supervisor: watchdog, global scale,  │
                │ microsecond timebase, fault handling │
                └──────────────────────────────────────┘
```

## 4.2 Clocks and resets

| Domain | Source | Used by |
| :--- | :--- | :--- |
| `ft` | 60 MHz from the FT2232H. Stops when no host has the device open | Only the FIFO interface and the two async FIFOs' USB sides |
| `sys` | The module's oscillator through a PLL to 48 MHz | Everything else |

- 48 MHz divides exactly to every supported baud rate: 16 clocks per bit at 3 Mbit/s, 24 at 2, 32 at 1.5, 48 at 1. If timing closes easily, 96 MHz gives the receiver finer sampling. Decide after first synthesis.
- The system domain must run with no USB host, so the watchdog, the supervisor link and the "no host" idle behaviour never depend on the `ft` clock.
- Resets are synchronised per domain. Loss of the `ft` clock is detected in the `sys` domain (a counter that stops being refreshed) and flushes the USB-side state.
- The module oscillator pin, and whether the FIFO clock lands on a dedicated clock input, must be confirmed from the module pinout. The throwaway build in the environment check routed the FIFO clock onto a global network without complaint.

## 4.3 USB side

- **ft245 interface:** the standard synchronous FIFO state machine. Reads whenever the bridge has data and the receive FIFO has room; writes whenever there is something to send and the bridge has room; pulses send-immediate after the last byte of a message so telemetry is not held by the bridge's latency timer. Bidirectional data pins with registered output enables.
- **Message parser:** hunts for the sync word, checks the header CRC, dispatches by type. Control messages go to a small register and command block. Frame payload bytes go straight into the frame FIFO while a CRC-32 runs alongside.
- **Message builder:** a priority multiplexer over reply sources (hello and topology replies, frame-done, bus replies, telemetry, status, events), each presenting a complete message.

## 4.4 Frame FIFO and slot-granular forwarding

The frame payload arrives already in consumption order (ragged byte interleave). Define the group size for slot `s` as `G(s) = B x (number of chains with more than s nodes)`, at most `80 x 396 = 31,680` bytes.

- The frame FIFO is a single block-RAM FIFO of 64 kB (two full groups; about a quarter of the device's block RAM).
- The sequencer starts transmitting slot `s` on all chains once the FIFO holds all `G(s)` bytes of that slot group. It then pops bytes round-robin across the active chains as the transmit slices ask for them.
- While a group is being transmitted (1.35 ms at 3 Mbit/s), USB refills the FIFO with the next one.
- If the next group is not complete when the current one finishes, the buses simply idle until it is. Idle between packets is legal, so slow USB stretches the frame and nothing breaks.
- When the last group is sent and the payload CRC-32 was good, the sequencer sends the latch. If the CRC was bad or the frame was superseded, it does not.

This removes the two risks the earlier drafts had: no whole-frame storage (the SDRAM on the module stays unused), and no underrun failure mode.

Per byte, the sequencer needs: the byte offset within the block, the slot index, a chain pointer, and the per-chain node counts. The chain pointer advances to the next chain whose node count exceeds the current slot.

## 4.5 Bus engine

### Transmit

- One shared baud counter and one shared packet state machine: `GAP`, `HEADER` (4 bytes), `PAYLOAD` (396 bytes or a command body), `CRC` (2 bytes). All chains are in the same state at the same time.
- 80 identical slices, each: a 10-bit shift register, a CRC-16 register, and an "active this slot" bit. Header bytes are identical across chains (same slot number, same sequence number). Payload bytes are per chain. An inactive slice holds its line at mark.
- Loading 80 payload bytes per byte-time: a byte-time is 160 system clocks at 3 Mbit/s and 48 MHz, so one FIFO read per clock into a holding register per slice has ample time.
- Command packets (`BUS_XFER`) use the same machinery with one active slice, or all slices for broadcasts.
- Rough size: 80 slices at about 40 LUTs is about 3,200 LUTs, under 10 % of the device.

### Receive and the reply window

- One UART receiver on the shared receive line, oversampling at the system clock, with a start-bit filter.
- The receive-select controller shifts an 80-bit one-hot pattern into the 74HC595 chain. The bit position for each chain index comes from the generated port table. Receive enables are active low at the transceivers, and the registers' output enable is held so that all receivers are off out of reset.
- Shifting 80 bits takes a few microseconds, done during the data phase before the packet that will be answered.
- Window sequence: last stop bit, release drivers, open capture, timestamp the first start bit, store bytes with CRC check into a small buffer, close after the configured time, re-enable drivers, hold mark for a packet gap.
- Raw capture mode (for discovery) stores every byte with a microsecond timestamp instead of parsing a single packet.

### Poll scheduler

Chooses which (chain, slot) to poll after each latch: round-robin by default, with host-set weights (for example, the last node of each chain more often) and a one-shot queue for explicit requests. It only writes the poll fields of the latch for the chosen chain and sets receive-select accordingly.

## 4.6 Global scale and watchdog

The `scale` byte in every latch is the minimum of:
- the host's ceiling (`SET_PARAMS`),
- the supervisor's requested limit (from the MCU link, updated at kilohertz rates),
- the watchdog ramp (falls to zero when no frame has latched for the timeout).

A dedicated fast input from the supervisor is not on the board; the interrupt line is the MCU-to-FPGA attention signal, so an urgent limit is: MCU writes the limit register over SPI, FPGA applies it at the next latch (at most one frame later), and may also send an immediate broadcast latch with the blank flag if the supervisor sets an emergency bit.

When no host is connected: lines idle at mark, drivers enabled, scale zero. A built-in idle pattern generator is a later option, not part of the first version.

## 4.7 MCU link

SPI slave with the STM32 as master, plus one interrupt line from FPGA to MCU (direction to be confirmed against the MCU pin configuration).

| Direction | Content |
| :--- | :--- |
| MCU to FPGA | Supervisor status block (copied verbatim into `SYS_STATUS`), requested scale limit, emergency blank, replies to `MCU_PASS` |
| FPGA to MCU | Host presence, streaming state, frame rate, global scale in force, lowest node supply voltage seen in telemetry, hottest node temperature, `MCU_PASS` requests |

A small register map with a fixed-size transfer keeps both sides trivial. The MCU polls at a fixed rate (1 kHz proposed); the interrupt asks for an immediate poll.

## 4.8 Resource estimate

| Block | LUTs (rough) | Block RAM |
| :--- | :-: | :-: |
| USB interface, parser, builder, CRC-32 | 1,500 | 2 small FIFOs |
| Frame FIFO | 200 | 64 kB |
| Bus engine: 80 slices, sequencer | 4,000 | per-chain tables, small |
| Receive, capture, receive-select | 500 | 2 kB |
| MCU link, registers, scheduler, watchdog | 1,000 | small |
| **Total** | **about 7,000 of 44,000** | **about 70 kB of 243 kB** |

The device is far larger than needed. That headroom is what makes later options (Ethernet input, idle pattern generator, more pixel formats, on-chip logic analyser for debugging) cheap.

## 4.9 Verification plan

- **Simulation first.** Every block has a cocotb testbench. The top-level bench has three models: an FT2232H FIFO model that plays host messages with realistic burstiness, a bus model with any number of simulated nodes per chain (which decode packets, check CRCs, and reply inside the window with configurable delay and clock error), and an SPI master model for the MCU.
- **Shared vectors.** The protocol test vectors ([USB protocol](02_protocol_usb.md), section 2.9) are replayed through the top-level bench: given this host frame, these exact bytes must appear on each chain.
- **Stress cases:** USB delivering one byte at a time with long stalls; back-to-back frames faster than the bus can send; a frame superseded mid-way; bad CRCs at every layer; `ft` clock disappearing mid-frame; reply arriving at the edges of the window; chains of length 0, 1 and maximum.
- **Timing:** nextpnr must report margin at the chosen system clock on the 45F, speed grade 6.
- **Hardware stages** are listed in [autonomous development](09_autonomous_development.md).

## 4.10 Gateware source layout (planned)

```
CentralControllerFPGA/rtl/
  top.v                 pins, PLL, resets
  usb/                  ft245_if, async_fifo, msg_parser, msg_builder, crc32
  bus/                  bus_sequencer, tx_slice, crc16, uart_rx, reply_capture, rx_select_595, poll_scheduler
  ctrl/                 registers, watchdog, scale, timebase, mcu_spi
  gen/                  generated from protocol yaml and port_table.csv (constants, tables)
CentralControllerFPGA/sim/
  models/               ft245_host, node_bus, mcu_spi
  test_*.py             cocotb tests per block and top level
```
