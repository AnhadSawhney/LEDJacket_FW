# 3. RS-485 Node Bus Protocol (FPGA to triangle nodes)

Version 0 draft. One bus per port; up to 80 buses run in lockstep. Parameters marked **measure** are fixed by experiments in the node development run.

## 3.1 Physical and character level

| Item | Value |
| :--- | :--- |
| Electrical | RS-485 half duplex, SN65176B at both ends |
| Characters | 8 data bits, no parity, 1 stop bit, least significant bit first |
| Baud rate | One of 1.0, 1.5, 2.0, 3.0 Mbit/s, chosen by the host at topology time. Development starts at 1.0. Target 3.0. **Measure** |
| Master | The FPGA. A node transmits only inside a reply window it was explicitly given |
| Idle | The FPGA holds its driver enabled and the line at mark between packets, except during reply windows |
| Packet boundary | At least 2 character times of idle (20 bit times) before every packet. Bytes inside a packet are contiguous |

### Clock accuracy

Nodes run from an internal RC oscillator with no crystal. At 3 Mbit/s the PY32F003 would use 8 clock cycles per bit with almost no divider resolution, so the baud rate cannot be fine-tuned with the divider. The oscillator itself has to be kept on frequency:

- Every packet starts with `0x55`, giving the receiver evenly spaced edges.
- A node measures how long a known-length packet took in its own timer ticks, compares with the expected bit count, and nudges its oscillator trim. This needs no extra pins.
- Whether the PY32F003 supports 8x oversampling and hardware auto-baud at all must be confirmed from its reference manual in the first stage. If 8x oversampling is not available, the ceiling is 1.5 Mbit/s and frame rate planning changes. **Measure.**

## 3.2 Packet format

All packets, both directions:

| Offset | Size | Field | Notes |
| :-: | :-: | :--- | :--- |
| 0 | 1 | `sync` | `0x55` |
| 1 | 1 | `type` | Bit 7 set means a reply from a node |
| 2 | 1 | `addr` | `0x00-0x3F` slot, `0xFE` by unique id (id follows in payload), `0xFF` broadcast. In replies: the sender's slot, or `0xFE` if unassigned |
| 3 | 1 | `arg` | Per type: frame sequence number, command argument, or payload length |
| 4 | n | payload | Length implied by `type` (fixed-size types) or given by `arg` |
| 4+n | 2 | `crc` | CRC-16/CCITT-FALSE over bytes 1 to 3+n, low byte first |

A node's receive rule is one sentence: after idle, take 4 bytes; if `sync` is right and `addr` is me, broadcast, or by-id, receive the rest and check the CRC; otherwise ignore everything until the next idle.

This is intentionally a conventional addressed-packet bus. A dropped or corrupted byte costs one packet for one node. Nobody counts bytes across a whole frame.

## 3.3 Display frames

One video frame is, per chain:

```
idle  SLOT_DATA(slot 0)  idle  SLOT_DATA(slot 1)  idle  ...  SLOT_DATA(slot N-1)  idle  LATCH  [reply window]
```

All chains send slot `s` at the same time. Chains with fewer nodes go idle early. The `LATCH` goes out on every chain at the same instant.

### `SLOT_DATA` (type `0x10` for RGB888)

| Field | Value |
| :--- | :--- |
| `addr` | Slot number |
| `arg` | Frame sequence number |
| payload | 396 bytes of pixel codes in the node's wire order |

402 bytes on the wire, 404 byte-times with the idle gap. The node stores the block in its staging buffer and records the sequence number. Nothing is displayed yet.

### `LATCH` (type `0x01`, broadcast)

| Field | Size | Value |
| :--- | :-: | :--- |
| `arg` | 1 | Frame sequence number |
| `scale` | 1 | Global brightness scale, 0 to 255 |
| `poll_slot` | 1 | Slot that should reply after this latch, or `0xFF` for nobody. The FPGA sets this to a real slot on at most one chain |
| `poll_what` | 1 | Which reply is wanted (section 3.5) |
| `flags` | 1 | Bit 0: blank now regardless of data |

Every node that holds a staged block with a matching sequence number makes it the displayed frame at the end of this packet. A node without a matching staged block keeps its current picture but still applies `scale`. All nodes on all chains therefore change picture within a few microseconds of each other, and a frame that was damaged on the way to the FPGA is never shown because the FPGA does not latch it.

### Why not one long byte train per chain

The November draft sent each chain one unbroken train and had every node count bytes to find its own block.

| | Byte train | Slot packets (this plan) |
| :--- | :--- | :--- |
| Overhead | About 0.1 % | About 2 % |
| A dropped byte | Shifts every later node's data | Costs one node one frame |
| Integrity check | One checksum over the whole train, which each node must compute over about 5 kB at up to 300 kB/s. That is a large share of the node's CPU | Each node checks only its own 402 bytes |
| Gaps in transmission | Any gap ends the frame, so the FPGA must have the entire frame ready before starting, or risk underrun | Gaps between packets are harmless. The FPGA can forward as USB data arrives |
| Simultaneous update | Chains of different length finish at different times | One latch for everyone |
| Node receive logic | Two-stage counting with reprogrammed DMA | Fixed header match |

The 2 % is a good trade.

## 3.4 Pixel data inside a block

- 3 bytes per LED, 132 LEDs, 396 bytes.
- **Order within the block is defined by the node firmware** for its own convenience and published in the node model file that the phone uses to build its wire table. Starting proposal: LED position along the string is the outer index (0 to 16), string number the inner index (0 to 7), each LED as green, red, blue. Strings with 16 LEDs skip the last position, so there is no padding.
- Each byte is a **perceptual code**, not linear light. The node expands it through a fixed table to 16-bit linear, multiplies by the global scale and its own thermal factor, and dithers the result over time to the LEDs' 8 bits. The exact curve is fixed during the dithering stage of development and written into the node model so the phone encodes with the inverse. **Measure.**

## 3.5 Replies and the reply window

Hardware constraints: all 80 drivers are enabled or released together, and the FPGA can listen to one port at a time.

Sequence for one reply:

1. Before the packet that requests a reply, the FPGA shifts the receive-enable pattern so that only the target port's receiver is on.
2. The FPGA sends the packet (`LATCH` with a `poll_slot`, or a command with the reply flag).
3. One character time after the last stop bit, the FPGA releases all drivers.
4. The addressed node waits a fixed turnaround (default 20 bit times after it detects end of packet), enables its driver, sends 2 characters of mark as a preamble, then its reply, then releases.
5. The FPGA captures bytes until the reply window ends (default 300 µs, configurable), re-enables its drivers, and holds mark for a packet gap before the next packet.

While the drivers are released, the bus is not actively held at mark on the other 79 chains (see the biasing note in [open questions](10_open_questions.md)). Nodes may see noise characters there. They are harmless by construction: a node only acts on a packet that follows idle, starts with `0x55`, and passes its CRC, and the FPGA always re-establishes idle before the next packet.

### `TELEMETRY` reply (type `0x81`)

| Field | Size | Notes |
| :--- | :-: | :--- |
| `status` | 1 | Flags: thermal derating active, current ceiling active, staged frame missed, supply low, reset since last poll, slot stored in flash, test mode |
| `temp` | 1 | Die temperature, 0.5 °C steps, offset −20 °C |
| `vdd` | 1 | Supply at the node, 20 mV steps from 2.8 V |
| `vdd_min` | 1 | Lowest supply seen since the last poll |
| `scale_local` | 1 | Brightness factor the node is applying itself |
| `est_ma` | 1 | Node's own current estimate, 10 mA steps |
| `crc_err`, `frame_err` | 1 each | Saturating counters since last poll |
| `refresh` | 1 | LED refresh rate achieved, 10 Hz steps |

Other `poll_what` values select an identity reply (unique id, hardware revision, firmware version, stored slot and chain) or a diagnostics reply (uptime, reset cause, oscillator trim, minimum stack headroom).

## 3.6 Commands

Fixed header as above; `arg` is the payload length. Bit 6 of `type` asks for a reply in the window that follows.

| Type | Name | Addressing | Payload | Reply |
| :-: | :--- | :--- | :--- | :--- |
| `0x20` | `PING` | Slot or id | none | Identity |
| `0x21` | `SET_SLOT` | By id | Slot, chain index, configuration tag, store-to-flash flag | Acknowledge |
| `0x22` | `SET_PARAM` | Any | Tag-value list: current ceiling, thermal thresholds, comms-loss timeout, dither mode, oscillator trim hold | Acknowledge if not broadcast |
| `0x23` | `IDENTIFY` | Any | Pattern (corner marker, whole node colour, slot number glyph, off), duration | none |
| `0x24` | `TEST_MODE` | Any | Sequence number. Sequence 1 is Anhad's: red 0.5 s, blue 0.5 s, green 0.5 s, white fade up and down over 3 s, then report temperature | Telemetry when polled afterwards |
| `0x25` | `RESET` | Any | Normal, or stay in bootloader | none |
| `0x30` | `DISCOVER` | Broadcast | Round seed, number of reply slots, reply slot duration, filter (all, or only nodes with no slot) | Identity in a randomly chosen reply slot |
| `0x31` | `MUTE` | By id | Mute discovery until told otherwise | Acknowledge |
| `0x32` | `UNMUTE_ALL` | Broadcast | none | none |
| `0x3x` | Bootloader set | By id or broadcast | Erase, write page, verify, run | Acknowledge. Only if a bootloader is adopted (section 3.9) |

## 3.7 Addressing

| Identifier | Size | Lifetime |
| :--- | :--- | :--- |
| Unique id | 96 bits from the MCU factory area | Permanent |
| Slot | 0 to 63, position along the chain from the controller outward | Assigned at commissioning, stored in the node's flash with the chain index and a configuration tag |

The phone's jacket configuration is the master record. The copy in node flash exists so a node can pick out its `SLOT_DATA` immediately after power-up. At connect time the host sweeps every expected (chain, slot) with `PING` and compares ids. A node whose stored configuration tag does not match keeps working and is reported.

## 3.8 Discovery (slotted ALOHA)

Purpose: find the unique ids of all nodes on one chain when their slots are unknown or untrusted. Run by the host through `BUS_XFER`; the FPGA only provides timing.

1. `UNMUTE_ALL`.
2. `DISCOVER` with a fresh seed and `S` reply slots of duration `T` (one identity reply plus guard time, about 150 µs at 3 Mbit/s).
3. Each unmuted node hashes its unique id with the seed, picks a reply slot `0..S-1`, waits that long, and transmits its identity.
4. The FPGA records the whole window and returns the raw bytes with timestamps. The host splits them by reply slot. A slot with a valid CRC is a found node. A slot with bytes and a bad CRC is a collision.
5. The host sends `MUTE` to each found node and checks the acknowledgement.
6. Repeat from step 2 with a new seed until two rounds in a row are silent.

With at most 13 to 27 nodes per chain and `S = 32`, two or three rounds usually finish a chain. Chains are independent buses, so the host can interleave rounds on different chains.

Discovery tells which nodes are on a chain, not their order. A pass-through bus has no electrical notion of order. Order comes from the scan step (light each node with `IDENTIFY` and observe), which belongs to the app's commissioning flow.

## 3.9 Firmware update over the bus (decision needed)

With 850 nodes sewn into a garment, reprogramming each through its Tag-Connect pads is not practical after assembly. Proposal: a small bootloader (target 4 KB) that speaks the same packet format, accepts a new application image over RS-485 addressed by unique id or broadcast, verifies it, and falls back to itself if the application is missing or corrupt. Broadcast update with per-node verification afterwards makes a whole-jacket update take minutes. This is planned as the last stage of the node development run and can be dropped if Anhad prefers. **Open.**

## 3.10 Failure behaviour

| Event | Node behaviour |
| :--- | :--- |
| Bad CRC on `SLOT_DATA` | Discard. Keep the previous picture at the next latch. Count it |
| `LATCH` missed | Keep the previous picture. The staged block is overwritten by the next frame |
| No valid packet for the comms-loss timeout (default 0.5 s) | Fade to black |
| Reset or power-up | LEDs off until the first valid latch |
| Addressed while slot unassigned | Ignores `SLOT_DATA`. Answers discovery and by-id commands |
| Garbage while the bus is released | Ignored: no idle-then-sync-then-CRC sequence |

## 3.11 Timing summary at 3 Mbit/s

| Quantity | Value |
| :--- | :--- |
| Bit time | 0.333 µs |
| `SLOT_DATA` plus gap | 1.347 ms |
| 13-node frame | 17.5 ms of data, 0.04 ms latch, about 0.3 ms reply window when polling |
| Poll coverage | One node per frame. About 850 nodes in 15 s |
| Identity sweep at connect | One `PING` exchange is about 0.4 ms, so 850 nodes take about 0.35 s |
