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

### H6. FIFO clock pin: resolved, no issue

The FT2232H's 60 MHz clock enters the FPGA on ball J20. Checked against the ECP5 pin database (Project Trellis, LFE5U-45F, CABGA381): J20 is `PCLKT2_0`, the true side of a dedicated primary clock input in bank 2. The clock reaches the global clock network directly, which is what the trial build did. Nothing to change.

For reference, the module's own oscillator pin on Colorlight boards is P3, which the database lists as a PLL input (`LLC_GPLL0T_IN`). Still to be confirmed against the i9 v7.2 pinout before use.

Side note from the same lookup: the receive line and the global driver-enable (balls W1 and V1) are dual-purpose configuration pins in bank 8. They are ordinary I/O once the FPGA has loaded, but for the fraction of a second while it is configuring they are not under gateware control. The 10 kΩ on the driver-enable net and the shift registers' output-enable keep the buses quiet during that time; worth a look with a scope at first power-up.

### H7. Charging the phone while it drives the jacket

**As built, the phone cannot charge through the data port.** The port has 5.1 kΩ pull-downs on both CC pins and nothing else, which declares the controller a power sink and a USB device. The phone therefore supplies 5 V and acts as host. The controller uses that 5 V only to run its logic, through a diode.

Why it is not a simple fix: on USB-C the default pairing is fixed. The side that supplies power is the host; the side that takes power is the device. The jacket needs the opposite combination: phone takes power **and** is host (the FT2232H can only ever be a device). The only standard way to get that is USB Power Delivery messaging:

1. The controller's port advertises itself as a power source (pull-ups on CC instead of pull-downs) and supplies 5 V on VBUS. The phone attaches as a sink and starts charging. At this moment the controller is nominally the host.
2. The controller sends a PD **data role swap**. The phone accepts and becomes host while continuing to sink power. Android phones accept this from accessories that also support the reverse; it is how docks and charging hubs work.

Hardware that would be needed on the data port (it is not there today):

| Part | Purpose |
| :--- | :--- |
| A USB-C PD port controller able to act as source and request a data role swap (a stand-alone part such as the TPS65987 or TPS25750 family, or a CC transceiver such as the FUSB302 driven by the STM32 with a second PD stack instance) | CC pull-ups, PD messaging |
| A 5 V VBUS power switch with current limit, fed from the system 5 V rail | Supplying the phone: 5 V at 1.5 A is 7.5 W, at 3 A is 15 W |
| Removal of the two 5.1 kΩ pull-downs, and no longer taking logic power from this port's VBUS | The port becomes a provider instead of a consumer |

Simple non-PD configuration chips cannot do this: they tie the data role to the power role.

**Options that need no board change** (the controller bill of materials is final):

| Option | How | Trade-off |
| :--- | :--- | :--- |
| A. Do nothing | Phone runs on battery | USB host plus rendering plus analysis may drain a phone in a few hours. Measure in app experiments |
| B. A USB-C hub or adapter with charging pass-through, between phone and jacket | The adapter contains exactly the PD controller described above. Phone plugs into it; the jacket's data port plugs into its USB port; its power input is fed from a small 5 V or PD source tapped from the jacket's supply or a power bank | An extra dongle in the pocket. High-speed data passes through the hub's USB 2.0 path, so throughput should be re-measured through it. Some pass-through adapters insist on a PD charger at their input rather than plain 5 V, so the specific adapter has to be tried |
| C. Wireless charging | A Qi pad in the phone pocket fed from the jacket's supply | No data-path impact at all. Inefficient and warm, about 5 to 10 W |
| D. Next board revision | Add the PD source parts above to the data port | Clean, single cable. Only if the controller is ever respun |

Recommendation: start with A and measure battery life with the real app. If it is not enough, B is the cheap fix and can be bought and tried in an afternoon. D is the right answer for a future revision.

A related point for whichever option: Android's USB host API works the same in all of them, so nothing in the app or protocol plan depends on this choice.

#### H7a. How much power the phone needs (Pixel 11 Pro)

These are estimates from typical figures for this class of phone, not measurements. The Pixel 11 Pro battery is about 4,850 mAh, roughly 18.8 Wh. The first app experiment should log battery current (Android `BatteryManager` reports it) to replace this table.

| Phone state | Estimated draw | Battery life with no charging |
| :--- | :-: | :-: |
| Screen off in pocket: render at 640x360, pack, USB host at high speed, basic music analysis (beat, bands, onset) | 2 to 3 W | 6 to 9 h |
| Same plus machine-learning stem separation running continuously | 4 to 6 W | 3 to 4.5 h |
| Same plus screen on with the dashboard | 5 to 7.5 W | 2.5 to 3.5 h |
| Extra today: the phone also powers the controller logic over VBUS whenever its 5 V is the higher of the two inputs | up to about 1 to 2 W | |

Target for "does not lose charge": the port must deliver at least **5 V at 1.5 A (7.5 W)**, and 5 V at 2 A (10 W) gives margin. Plain 5 V is enough; no higher PD voltage is needed. Two cautions: a phone in a warm pocket under load will throttle charging by itself above roughly 40 °C battery temperature, and once the phone is the power sink the "extra" row disappears.

#### H7b. Simplest circuit, weighed against the existing bill of materials

**Update, 2026-12-19: implemented in the controller schematic with a different chip.** The LDR6028 is not stocked by LCSC, so the schematic (LEDJacket_PCB main, block "PHONE CHARGING" in Section 3) uses a **TI TPS25751S** instead. TI confirms this exact use (source 5 V, then swap to USB device) on its support forum. What is drawn:

- U44, second TPSM5601R5 from the PD / XT60 rail, 5.22 V at 1.5 A.
- U45, LM66200 picking the higher of that buck and the MR60 5 V direct rail.
- U46, TPS25751S on the data port CC pins. Its built-in 5 V switch (3 A, current limit, reverse blocking) drives VBUS, so no separate VBUS switch is needed.
- No configuration EEPROM (Anhad, 2026-12-19). The TPS25751S is on `MCU_I2C` at target address 0x21, and the only other device there is the IMU.
- New unique parts: TPS25751SRSMR only. The CC filter capacitors use the existing 470 pF value. R60 and R63 are DNP.

**Firmware requirement (STM32G474):** with no EEPROM the TPS25751S waits in patch mode after power-up. The STM32 must push the configuration image over I2C at every boot, using the patch-burst tasks in TI's host interface manual, before the port will act as a PD source. The image comes from TI's web tool (source and DFP at attach, 5 V PDO only, initiate and process swap to UFP) and is stored in MCU flash. `I2Ct_IRQ` is not wired, so the MCU polls. Until this exists the phone will not charge from the port.

Open point: with only a laptop attached and the jacket unpowered, the port starts in dead-battery sink mode with no configuration, and the STM32 then loads a source-only one, which may drop the laptop's power. This needs a bench check and possibly a dual-role configuration.

The text below is the earlier LDR6028 proposal, kept for reference.

The STM32G474 has a single USB PD interface and the power port already uses it, so the MCU cannot run the data port with no added part. The smallest change found is **one new unique part**:

| Item | Part | On the bill of materials today? |
| :--- | :--- | :-: |
| PD controller on the data port's CC1 and CC2 | **LDR6028** (Legendary, SOP-8). Made for exactly this: it sources 5 V to the phone, then sends the data role swap by itself so the phone becomes host while charging. No firmware, no I2C | **NEW** (the only new part) |
| VBUS switch with reverse blocking | LM66200DRLR, one channel used. 2.5 A, 40 mΩ, active-low `ON` pin, blocks current when VBUS is higher than its input | Yes (U34, U42 use it) |
| Fixed 5 V supply for the phone | Second TPSM5601R5 with its usual passives, 1.5 A | Yes (logic buck) |
| Decoupling and pull resistors | 10 µF, 100 nF, 10 kΩ | Yes |
| Remove | R60 and R63, the two 5.1 kΩ CC pull-downs. The LDR6028 takes over both CC pins | |

Wiring:

1. LDR6028 `CC1`/`CC2` to J38 CC1/CC2. `VDD` from the 3.3 V or 5 V logic rail, `PDLDO` to its capacitor.
2. 5 V source: **a second TPSM5601R5 module** (the same part and passives as the existing 1.5 A logic buck, so no new unique item), dedicated to the phone, into LM66200 `VIN1` (tie `VIN2` to ground), `VOUT` to `+5V_USB_DATA`. It gives a fixed 5 V at 1.5 A, 7.5 W, with its own current limit, so the PTCs are not needed. The LED rail is **not** usable: Anhad confirmed (2026-12-19) that it is trimmed dynamically down to about 4 V to cut LED driver dissipation. A USB source must hold 4.75 to 5.5 V, and at 4 V the phone's charger has no headroom over a 4.2 to 4.45 V battery and will stop charging. Sharing the existing logic buck would give about 5 W at best and risks browning out the FPGA, because the phone draws whatever current the port advertises.
3. LDR6028 `VBEN` to LM66200 `ON`, so VBUS is only driven after a phone attaches. `VDET0` senses that the 5 V source is present.
4. D6 can stay. It lets a laptop still power the logic during bring-up, and the LM66200 blocks back-feed into the LED rail.

Things that are not known and must be tried on a bench before any board change:

- The LDR6028 datasheet is thin: no application circuit, `VBEN` polarity is not stated (an inverter from existing parts may be needed between it and `ON`), and its advertised current is not stated. It is a single-source part, stocked by LCSC.
- Behaviour with a laptop as host on the same port. The LDR6028 will try to source 5 V to the laptop and then swap data roles. This should work but must be tested, since the Windows development harness uses this port.
- Whether the Pixel accepts the swap and keeps high-speed data to the FT2232H stable while charging.

**Cheapest proof:** the common "OTG plus charging" USB-C adapters are built on this chip family. Buying one and running Pixel 11 Pro, adapter, controller data port, with 5 V fed into the adapter, tests all three unknowns with no board change (this is option B above). If it works, the same chip goes on the board at the next revision.

Fallback if the LDR6028 disappoints: an FUSB302B on the STM32's I2C2 with a second PD stack instance. Also one new part, fully documented and multi-sourced, but it costs significant MCU firmware. TI TPS25750 class controllers work too but bring more parts and a configuration image. The STUSB4700 cannot do the data role swap.

This is a board change, and the controller bill of materials is recorded as final, so it is Anhad's call (decision F10).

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
| F10 | Phone charging through the data port: add an LDR6028 (one new part) plus existing LM66200 and a second TPSM5601R5 | Buy an LDR6028-based OTG charging adapter and test with the Pixel first. Add to the board only if that works and measured battery life is not enough |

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
