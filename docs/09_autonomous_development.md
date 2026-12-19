# 9. Autonomous Development Approach

Anhad's intent: an agent develops each part of the project on its own, stacking one capability on another, with a real instrument confirming every step. The triangle node run is the model ([document 7](07_triangle_node_development_run.md)). This document applies the same pattern to the rest.

## 9.1 The pattern

Every run has four ingredients:

| Ingredient | Meaning |
| :--- | :--- |
| An actuator | A way for the agent to change the system: build and flash, send data, set a supply, set a load |
| A sensor | A way to observe the real result that does not depend on the code under test: a camera, a logic analyser, a current meter, a second device on the bus |
| A staged plan | Capabilities in dependency order, each with checks written before the code |
| A growing regression suite | Every stage's checks are kept and re-run, so progress is never lost silently |

And the same rules: evidence for every accepted stage, safety limits outside the code under test, work on a branch with a tag per stage, stop and ask on repeated failure or a safety trip.

The independent sensor is what makes autonomy trustworthy. Code that checks itself can be wrong in the same way twice.

## 9.2 Order of the runs

```
 node run (needs: jig, webcam, RS-485 adapter)  ──────────────┐
                                                              ├─► integration: controller + real chains
 FPGA run, simulation half (needs: nothing)  ─► hardware half ┤
                                                              │
 supervisor run (needs: controller board, PD sources, load) ──┘
 app engine (needs: nothing until integration)
```

The node run and the FPGA simulation half can start immediately and in parallel. They meet at the protocol documents and the shared test vectors, which is why those come first.

## 9.3 FPGA run

### Simulation half (no hardware)

Sensor: the testbench models (a host on the FIFO side, simulated nodes on every chain, the supervisor on SPI). They are written from the protocol documents, not from the gateware, and are checked against the shared vectors.

| Stage | Capability | Check |
| :-: | :--- | :--- |
| F0 | Project builds; an empty top level places and routes with the generated constraints | Timing report |
| F1 | FIFO interface and async FIFOs | Bytes in equals bytes out under random stalls in both directions |
| F2 | Message parser and builder; hello | Malformed input never wedges the parser |
| F3 | One transmit slice, then 80; packet framing and CRC | Simulated node accepts every packet |
| F4 | Frame FIFO and slot-granular sequencer; latch | Shared vectors: host frame in, exact chain bytes out, for several topologies |
| F5 | Receive, reply window, receive-select shifting; polling | Replies at the edges of the window; one-hot receive-select verified against the port table |
| F6 | `BUS_XFER`, `BUS_SWEEP`, raw capture | Simulated discovery round trip |
| F7 | Watchdog, scale, MCU link | Host disappears mid-frame; supervisor limits |
| F8 | Stress and soak in simulation | Hours of randomised traffic with no divergence between models and gateware |

### Hardware half

| Stage | Set-up | Sensor |
| :-: | :--- | :--- |
| H1 | The Colorlight module alone on a SODIMM breakout, or the controller with no LED power. Load a bitstream | The module's LED, JTAG readback |
| H2 | USB link: host test tool sends and receives messages | The host tool's own counters; throughput and stall measurements (this also answers the app plan's USB throughput question from a laptop, then from the phone) |
| H3 | Transmit on a few ports | Logic analyser on the RS-485 lines, decoded and compared with the vectors |
| H4 | One real node in the jig on one port | The node's webcam and debug channel: the full chain from laptop to light |
| H5 | Reply path with one node, then several chains | Telemetry counts, logic analyser on driver enable and the shared receive line |
| H6 | All 80 ports with a loopback or analyser sampling fixture | Every port sends the right data; receive-select picks the right port |
| H7 | A full-length chain at full rate | Error counters over hours; supply and temperature |

## 9.4 Supervisor run

Covered in [document 8](08_central_controller_mcu.md). Actuators: a programmable PD source or a set of chargers, a bench supply on the XT60 and MR60 inputs, an electronic load on the LED rail. Sensors: bench meters with a data interface, a current probe and logic analyser, the supervisor's own report cross-checked against them. The LED rail is exercised into the electronic load long before a jacket is connected.

## 9.5 App engine

The app plan already contains the equivalents: a virtual jacket fed by the FPGA simulator, recorded music-state replay, and golden-frame comparison between Windows and Android. The sensor there is the simulator plus reference frames. When hardware exists, the node webcam closes the loop end to end: a known frame rendered on the laptop must be the frame the camera sees.

## 9.6 Integration stages

| Stage | Proves |
| :-: | :--- |
| I1 | Laptop host tool → controller → one node. First time all three protocols run together |
| I2 | One full chain: frame rate, power per chain, voltage along the chain from telemetry, fuse behaviour at the current ceiling |
| I3 | Several chains: simultaneous latch (filmed with a high-speed camera or phone slow motion), polling across chains |
| I4 | Discovery and commissioning on real chains from the host tool |
| I5 | Supervisor in the loop: budget from a real charger, limiting, faults, with LEDs as the load |
| I6 | Phone as host: throughput, heat, battery |
| I7 | A populated garment panel |

## 9.7 What the agent needs from Anhad for any run

- The rig, powered and connected to the computer the agent runs on, with instruments reachable by script.
- A statement of the safety envelope: maximum supply current, maximum board temperature, what must never be driven.
- Permission to write code for that run, and where it may commit (the plan assumes a branch per run that Anhad merges).
- Availability for the "stop and ask" cases. Everything else proceeds without him.

## 9.8 Shared infrastructure to build first

In order, because every run uses them:

1. The protocol definition file and generated constants ([USB protocol](02_protocol_usb.md), section 2.9).
2. The protocol test vectors.
3. A host-side Python library that speaks both protocols. It becomes the controller emulator for the node run, the host tool for the FPGA run, and the reference for the app's packer.
4. The rig libraries (camera, probe, supply, logic analyser).
