# 10. Open Questions and Hardware Observations

## 10.1 Things noticed in the schematics that need Anhad's eye

These came out of reading the board files while planning. They are observations, not changes. The schematic is the authority and Anhad decides.

### H1. Bus termination at the far end

Each TriangleNode has a footprint for `R11`, 120 Ω across RS-485 A and B, marked do-not-populate, and the controller has 120 Ω at each port. So as built, a chain is terminated at the controller end only.

- That is the right default: fitting `R11` on every node would put 14 resistors in parallel on a 13-node chain (about 8.6 Ω), which the SN65176B cannot drive.
- Open choice: fit `R11` on the last node of each chain, or leave the far end open. A chain is a metre or two long, so a reflection returns in tens of nanoseconds against a 333 ns bit at 3 Mbit/s, and an open end will very likely be fine. The node run's baud sweep can be repeated on a full-length chain both ways to settle it.

### H2. No idle bias on the buses

Neither board has pull-up and pull-down resistors on A and B. Whenever the FPGA releases its drivers for a reply window (all 80 at once, because driver enable is global), every bus sits at about 0 V differential, where the SN65176B's receiver output is undefined.

The protocol is designed to tolerate this (nodes act only on idle, then sync byte, then valid CRC; the replying node sends a mark preamble; the FPGA re-establishes idle afterwards). The cost is some spurious receive activity on 79 chains during each reply window. A pair of bias resistors per port at the controller would remove it. Not required for the plan to work, worth knowing.

### H3. Driver enable is global, receive is one-at-a-time

Confirmed from the boards, and the protocols are built around it: one node can answer per reply window across the whole jacket. Whole-jacket telemetry takes about 15 seconds per sweep, and discovery runs one chain at a time.

### H4. The node has no crystal

High baud rates depend on keeping the internal oscillator on frequency by measuring incoming packets. Planned, and measured early in the node run. If it cannot hold 3 Mbit/s across temperature, the fallback is 2 or 1.5 Mbit/s and a lower frame rate (about 37 or 28 per second for 13-node chains), or the two-bytes-per-LED pixel format.

### H5. One node at full white equals the port fuse

132 LEDs at 15 mA is 1.98 A against a 2 A fuse per port. The firmware plan adds a per-node current ceiling so no single sender can trip a fuse, and the app shapes brightness per chain. Real per-channel and idle currents are measured in stage 2 of the node run.

### H6. FIFO clock pin

The FT2232H's 60 MHz clock enters the FPGA on ball J20. The trial build routed it onto a global clock network, but whether J20 is a dedicated clock input has not been checked against the ECP5 pin list. If it is not, timing at the FIFO interface needs care (still workable at 60 MHz).

### H7. The phone is not charged through the data port

The data port powers the controller's logic from the host and does not feed power back. The original brief wanted the phone to charge at low power while connected. As built, the phone runs on its battery. Noted in the app plan as well.

## 10.2 Decisions

| # | Decision | Recommendation |
| :-: | :--- | :--- |
| F1 | Slot packets with a separate latch, instead of one byte train per chain | Adopt (reasons in the RS-485 protocol, section 3.3) |
| F2 | Discovery and commissioning logic in the host, with the FPGA providing timed transfers | Adopt |
| F3 | Firmware update over the bus (bootloader in every node) | Adopt, as the last node stage. Decide before nodes are sewn in |
| F4 | Node per-unit current ceiling | Adopt |
| F5 | Dither design: sub-frame ring by default, running sigma-delta as an option | Decide from webcam measurements in stage 5 |
| F6 | Supervisor build system: CMake and GCC from the CubeMX project, not PlatformIO | Adopt unless Anhad wants PlatformIO everywhere |
| F7 | Adjustable LED rail voltage | Defer. Fixed 5 V first |
| F8 | Which branch autonomous runs commit to | A branch per run, merged by Anhad |
| F9 | The November drafts | Moved to `docs/superseded/`. Delete when no longer useful |

## 10.3 Information needed before the node run

| # | Question |
| :-: | :--- |
| R1 | Which SWD probe is in the jig? |
| R2 | Which webcam, and can it be enclosed or shaded? |
| R3 | How is the jig powered, and is there current measurement the computer can read? |
| R4 | Is there a USB RS-485 adapter capable of 3 Mbit/s, or should one be chosen? |
| R5 | Is a logic analyser available? |
| R6 | Can two or three more nodes be chained to the jig node for discovery tests? |
| R7 | Safety envelope: maximum current and board temperature the agent may reach unattended |

## 10.4 Facts still to establish (owned by the development runs)

| Fact | Established in |
| :--- | :--- |
| PY32F003 USART: 8x oversampling, auto-baud, idle interrupt behaviour; DMA request mapping; CRC unit polynomial; oscillator trim step | Node stage 0, from the reference manual |
| Exact MCU pin names for strings, USART and driver enable | Node stage 0, from schematic and datasheet |
| Highest reliable baud rate across temperature | Node stage 6 |
| LED refresh rate and dither depth achievable | Node stages 3 and 5 |
| LED current per channel, idle current, LED minimum supply for correct colour | Node stages 2 and 4 |
| The colour transfer curve | Node stage 5 |
| PlatformIO platform builds and flashes this part | Node stage 1 |
| Module oscillator pin; FT2232H EEPROM contents; Windows driver arrangement for FIFO plus JTAG | FPGA stage H1 and H2 |
| USB throughput and stall statistics, laptop and phone | FPGA stage H2 |
| Reply window timing margins with real cable lengths | FPGA stage H5 |

## 10.5 Environment limits met while preparing this plan

- The cloud session can reach GitHub releases, so the FPGA toolchain installs and runs there. A trial design was built to a bitstream.
- It cannot reach the PlatformIO package registry, so no PlatformIO build has been run. That check moves to Anhad's machine.
- STM32CubeMX is a desktop application; switching the supervisor project's toolchain has to happen on a machine that has it.
- No hardware is reachable from the cloud. All hardware stages run on Anhad's computer.
