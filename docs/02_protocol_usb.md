# 2. USB Link Protocol (host to FPGA)

Version 0 draft. Multi-byte fields are little-endian. This document is the authority for the link; the app's packer and the gateware's parser are both written against it, and both are tested against the shared vectors described in section 2.9.

## 2.1 Transport

| Item | Value |
| :--- | :--- |
| Device | FT2232H, channel A, FT245 synchronous FIFO mode. Channel B is reserved for JTAG programming of the FPGA |
| Endpoints | Channel A bulk OUT and bulk IN, high-speed, 512-byte packets |
| Host setup after open | Reset, purge, set the latency timer to its minimum, select synchronous FIFO bit mode. The EEPROM must already configure channel A as a FIFO |
| Host read quirk | Every IN packet from the FT2232H begins with 2 status bytes that must be discarded |
| Flow control, host to FPGA | Automatic. If the FPGA stops reading, the bridge's buffer fills and host writes block |
| Flow control, FPGA to host | The FPGA writes only when the bridge reports space. Telemetry is small and droppable |
| Clocking | The bridge supplies the 60 MHz FIFO clock, and only while the host has the device open in FIFO mode. The FPGA cannot rely on this clock existing |

## 2.2 Message envelope

Every message in both directions:

| Offset | Size | Field | Notes |
| :-: | :-: | :--- | :--- |
| 0 | 4 | `sync` | `4C 4A 55 01` ("LJU" and a framing version) |
| 4 | 1 | `type` | Section 2.4 and 2.5 |
| 5 | 1 | `seq` | Sender's counter for this type |
| 6 | 1 | `flags` | Per type |
| 7 | 1 | `reserved` | Zero |
| 8 | 4 | `length` | Payload bytes that follow the header |
| 12 | 2 | `epoch` | Topology epoch (video frames), otherwise zero |
| 14 | 2 | `hcrc` | CRC-16/CCITT-FALSE over bytes 0 to 13 |
| 16 | n | payload | |
| 16+n | 4 | `pcrc` | CRC-32 (IEEE) over the payload. Present even when n = 0 |

Parser rules:
- Hunt for `sync`, verify `hcrc`, then trust `length`. A bad `hcrc` means resume hunting one byte later.
- A message type the receiver does not know is skipped using `length`.
- The maximum payload is advertised in the hello reply.

## 2.3 Video frame payload

Set by `SET_TOPOLOGY`:
- `C`: number of active chains, in chain index order (the gateware's port table defines which physical port each index is).
- `N[c]`: nodes on chain `c`.
- `B`: bytes per node for the pixel format (396 for RGB888).
- `L[c] = N[c] * B`.

Payload order is a **ragged byte interleave**:

```
for k in 0 .. max(L)-1:
    for c in 0 .. C-1:
        if k < L[c]:
            emit pixel_byte(chain c, offset k)
```

`pixel_byte(c, k)` is byte `k mod B` of the block for slot `k div B` on chain `c`, in the node's wire order (defined by the node firmware, section 3.4 of the RS-485 document). The payload contains pixel bytes only. Node packet headers, checksums and gaps are added by the FPGA.

Because all blocks are the same size, the first `C_active(0) * B` bytes of the payload are exactly slot 0 of every chain, the next group is slot 1 of every chain that has one, and so on. The FPGA forwards one slot group at a time.

`flags` for a frame:

| Bit | Meaning |
| :-: | :--- |
| 0 | Latch when complete (normally 1). 0 stages the frame without displaying it |
| 1 | Poll: let the FPGA's scheduler poll one node after this frame |
| 7:2 | Reserved |

A frame whose `epoch` differs from the FPGA's current topology epoch is discarded whole.

A frame whose `pcrc` fails has usually been partly forwarded already. The FPGA simply does not send the latch for it. Nodes keep showing the previous picture, and the staged data is overwritten by the next frame.

## 2.4 Host to FPGA messages

| Type | Name | Payload |
| :-: | :--- | :--- |
| `0x01` | `HELLO` | Host protocol version (major, minor), host kind |
| `0x02` | `SET_TOPOLOGY` | Pixel format, baud code, `C`, then `N[c]` for each chain index (0 for unused ports), configuration hash (8 bytes, echoed in status) |
| `0x03` | `SET_PARAMS` | Tag-value list: brightness ceiling, poll policy, watchdog timeout, idle behaviour, reply window length |
| `0x10` | `FRAME` | Section 2.3 |
| `0x20` | `BUS_XFER` | Chain index, flags (expect reply, broadcast to all chains), reply window in microseconds, then one complete node bus packet body to transmit. The FPGA frames it, sends it, optionally listens, and answers with `BUS_REPLY` |
| `0x21` | `BUS_SWEEP` | A packet body template and a list of (chain, slot) pairs. The FPGA performs one `BUS_XFER` per pair back to back and returns the replies in one message. Used for the connect-time check of every node in well under a second |
| `0x30` | `GET_STATUS` | Which status block |
| `0x40` | `MCU_PASS` | Opaque bytes forwarded to the supervisor MCU (settings, firmware queries) |

`BUS_XFER` and `BUS_SWEEP` are refused while frames are being streamed unless the host sets a flag that lets the FPGA insert them between frames.

## 2.5 FPGA to host messages

| Type | Name | Payload | When |
| :-: | :--- | :--- | :--- |
| `0x81` | `HELLO_REPLY` | Gateware version and build id, protocol version, number of ports, port label for each chain index, supported pixel formats and baud codes, maximum payload, buffer size, supervisor firmware version | After `HELLO` |
| `0x82` | `TOPOLOGY_REPLY` | Status, new topology epoch, frame period in microseconds at this topology | After `SET_TOPOLOGY` |
| `0x90` | `FRAME_DONE` | Frame `seq`, result (latched, staged, dropped: epoch, dropped: payload check, dropped: superseded), time from first byte to latch in microseconds | After every frame. This is the host's pacing and latency signal |
| `0x91` | `NODE_TELEMETRY` | Chain, slot, then the node's reply body | After each successful poll |
| `0x92` | `POLL_MISS` | Chain, slot, reason (no reply, bad checksum) | After each failed poll |
| `0xA0` | `BUS_REPLY` | Request `seq`, chain, bytes captured, framing and checksum status, microseconds from end of transmit to first reply byte | After `BUS_XFER` |
| `0xA1` | `SWEEP_REPLY` | Per pair: status and reply body | After `BUS_SWEEP` |
| `0xB0` | `SYS_STATUS` | Section 2.6 | Periodically (default 20 per second) and on request |
| `0xB1` | `EVENT` | Code and arguments: fault raised or cleared, supply changed, watchdog fired, supervisor reset | When it happens |
| `0xC0` | `MCU_REPLY` | Opaque bytes from the supervisor | After `MCU_PASS` |

## 2.6 System status block

Fields are grouped by origin so that either side can grow independently. Exact layout to be fixed with the gateware and supervisor firmware.

| Group | Fields |
| :--- | :--- |
| Link | Frames received, latched, dropped by reason; USB receive buffer high-water mark; time the forwarder spent waiting for USB data in the last second; bus transmit errors |
| Display | Current topology epoch and configuration hash, baud code, global scale in force and who lowered it (host ceiling, supervisor, watchdog) |
| Polling | Polls sent, replies, misses |
| Supervisor (copied from the MCU) | Supply source, negotiated voltage and current, input voltage, LED rail voltage, LED current, 5 V system rail, controller temperature, buck state, fault flags, requested scale |
| Timing | Microsecond counter value at the moment of the last latch |

## 2.7 Pacing

- The host sends each frame as one burst from a dedicated thread, on a timer at the frame period from `TOPOLOGY_REPLY`.
- The FPGA forwards a slot group as soon as all of its bytes are buffered (FPGA architecture, section 4.4). If USB delivers slowly, the frame simply completes later. There is no underrun failure, only a longer frame.
- `FRAME_DONE` tells the host how long each frame really took. If frames take longer than the period, the host lowers its rate. If a new frame's header arrives while an older complete frame is still waiting to start, the older one is dropped as superseded.
- If no frame is latched for the watchdog timeout, the FPGA ramps the global scale to zero and reports it.

## 2.8 Start-up sequence

1. Host opens the bridge and selects FIFO mode. The FIFO clock starts; the FPGA's USB side comes out of reset.
2. `HELLO` and `HELLO_REPLY`. Versions are compared. The host rebuilds its wire table from the reported port labels.
3. `SET_TOPOLOGY` and `TOPOLOGY_REPLY`.
4. `BUS_SWEEP` to confirm every expected node (identity check).
5. `SET_PARAMS`.
6. Frames.

## 2.9 Shared definitions and test vectors

- `protocol/ledjacket_protocol.yaml` (to be created with the first code): every constant in this document and the RS-485 document. Headers for C, a Verilog include, a Python module and the app's constants are generated from it.
- `protocol/vectors/`: byte-exact examples. For a set of small topologies: a frame as the host sends it, and the exact bytes that must appear on each chain. The app's packer, the gateware testbench and the host rig tools are all checked against the same files.

## 2.10 Not decided

| Item | Options |
| :--- | :--- |
| Further pixel formats (RGB565, palette) | Add when RGB888 at the achieved baud rate is not enough |
| Whether supervisor data needs a second path | This plan carries it through the FPGA. The supervisor's own USB port stays available for service use |
| Ethernet input | The RJ45 is wired. A later option for driving the jacket from a laptop over a long cable |
