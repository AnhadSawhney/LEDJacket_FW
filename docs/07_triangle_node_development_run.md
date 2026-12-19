# 7. Triangle Node Development Run

How the node firmware gets written: by an agent working autonomously on a real node in Anhad's programming and test jig, with a webcam on the LEDs, adding one capability at a time and proving each before moving on.

## 7.1 The loop

```
          ┌────────────────────────────────────────────────────────────────┐
          ▼                                                                │
   pick next stage ─► write the checks first ─► implement ─► build ─► flash ─► run checks
                                                                           │
                         all checks pass, including every earlier stage's  │  a check fails
                         ◄─────────────────────────────────────────────────┤
          commit, tag, write the stage report                              ▼
                                                               diagnose (logs, captures,
                                                               logic analyser), fix, repeat
```

Rules of the run:

1. **Checks before code.** Each stage starts by writing the automated checks that will prove it, and seeing them fail.
2. **Stack, never replace.** Every stage's checks join a regression suite. The whole suite runs before a stage is accepted, so a later feature cannot silently break an earlier one.
3. **Evidence.** Each accepted stage leaves a short report in `TriangleNodeFirmware/devlog/`: what was built, the measurements, and the webcam images or plots that show it working.
4. **Safety limits are part of the rig, not the firmware.** The bench supply's current limit and the firmware's brightness cap are set so that no firmware bug can overheat the board.
5. **Stop and ask** after three failed attempts at the same problem with no new information, on any safety limit trip, or when a decision in this plan turns out to be wrong. Otherwise keep going.
6. **Work on a branch** (`node-dev`), one commit per accepted stage, tagged `node-stage-N`. Anhad merges to main when he has looked at the reports.

## 7.2 The rig

What the agent needs to see and touch. Items marked **ask** need Anhad's input before the run starts.

| Capability | Equipment | Purpose |
| :--- | :--- | :--- |
| Program and debug | SWD probe on the jig's Tag-Connect pogo pins. **Ask: which probe** | Flash, reset, read memory, the debug channel |
| See the LEDs | Webcam on a fixed mount looking square at the node, in a shroud or dim room. Must allow manual exposure, gain, white balance and focus over UVC. A neutral-density filter or diffuser, because bare LEDs saturate a webcam at very low codes. **Ask: camera model** | Every visual check |
| Power with measurement | A bench supply with a programmable current limit and current readback over USB, or a fixed 5 V supply plus a USB current and voltage monitor. **Ask** | Safety limit, power model, brown-out tests |
| Be the controller | A USB to RS-485 adapter that can do 3 Mbit/s with controllable direction timing (FT232H or FT2232H based), on a Pico-Lock cable. **Ask** | Every bus stage before the real FPGA exists |
| See fast signals | A logic analyser (8 channels, 24 MS/s or better) on one LED data line, the RS-485 receive and transmit pins and the driver-enable pin. Strongly recommended | LED bit timing, reply turnaround, refresh rate. A webcam cannot see microseconds |
| Heat | Nothing extra: the node heats itself. An external thermometer or thermocouple on the board is useful for calibrating the internal sensor | Thermal stages |
| More nodes | Two or three additional nodes daisy-chained off the jig node's second connector, outside the camera's view | Discovery collisions, chain behaviour |
| Host | Anhad's ThinkPad, with the agent running on it (Remote Control) | Runs the toolchain and the rig scripts |

Rig software lives in `rig/` (Python): camera capture and analysis, probe control, supply control, the controller emulator, the logic analyser capture, and the pytest suite that ties them together.

## 7.3 What a webcam can and cannot verify

| Can | How |
| :--- | :--- |
| Which LEDs are lit | Calibration pass: light each of the 132 LEDs alone, record its image position. Thereafter each LED has its own region of the image |
| That the LED order and geometry match the design | Fit the 132 measured positions to the LED coordinates from the KiCad board. A wrong string order or a swapped pair shows up as a large fit error. The same data becomes the node model the app uses |
| Colour | Channel ratios in each LED's region, with the camera's white balance locked |
| Relative brightness | Sum over the region at fixed exposure. The camera's response is linearised once by stepping a known LED through codes at several exposure times |
| Brightness resolution below one LED step | Long or multiple exposures average the dither. Stepping the 16-bit target in small increments must give a smooth, monotonic measured ramp |
| Visible flicker and banding | A rolling-shutter camera turns temporal flicker into stripes. Short exposures at several settings reveal refresh and dither artefacts that an eye would catch |
| Stuck, dead or dim LEDs | Outliers against neighbours |
| Thermal behaviour over time | Brightness falling as the node derates, logged against reported temperature |

| Cannot | Use instead |
| :--- | :--- |
| Microsecond timing (LED bit widths, reply turnaround) | Logic analyser |
| Refresh rate above half the camera frame rate, exactly | Logic analyser, and the firmware's own counter |
| Absolute brightness or colour accuracy | Not needed; relative is enough |
| Bus error rates | Counters in the controller emulator and in node telemetry |
| Simultaneous latch across nodes | Later, on the real controller with a faster camera or photodiodes |

Camera settings are fixed per check and stored with the results. Each visual check takes a dark frame first and subtracts it.

## 7.4 Stages

Order chosen so that each stage needs only what earlier stages proved, and safety comes before power.

### Stage 0: Rig bring-up (no firmware)

- Probe connects; unique id and factory calibration values read out and saved.
- Camera returns frames with manual settings; the board outline is found; supply reports voltage and current.
- RS-485 adapter passes a loopback test at each baud rate.
- Read the pin names from the schematic and datasheet into `board.h`. Read the reference manual sections for USART oversampling, auto-baud, DMA request mapping, oscillator trim, and the CRC unit, and record the answers in the devlog, since several protocol parameters depend on them.

Exit: every instrument is scriptable and a no-op test run passes.

### Stage 1: Alive

- Empty project builds and flashes. System clock configured. Debug channel works both ways.
- Measure the oscillator frequency against the host clock (timer ticks reported over the debug channel across 10 s).
- Watchdog on, and proven to reset a deliberately hung build.

Exit: build, flash, command, response, all scripted. Oscillator error recorded.

### Stage 2: First light

- Drive one string, one LED, a dim green, with the simplest waveform method.
- Logic analyser confirms bit timings against the LED datasheet.
- Extend to all 8 strings, still static.
- **Webcam calibration:** light each LED alone, build the position map, fit it to the board coordinates.
- Hard brightness cap in firmware, and the bench current limit set just above what the cap allows.

Exit: all 132 LEDs individually addressable, each showing red, green and blue correctly in the right place. Map fit error within half the LED pitch. Idle and per-channel current measured.

### Stage 3: Continuous refresh engine

- Implement waveform methods A, B and C from [document 6](06_triangle_node_firmware.md) far enough to measure each: achievable refresh rate, CPU time left over, timing jitter with a busy bus simulated.
- Choose one. Record why.
- Display buffer and plane builder. Test patterns commanded over the debug channel.
- Self current ceiling (estimate and scale).

Exit: a stable picture from the display buffer at a measured refresh rate; no flicker visible to the camera at any exposure; current never exceeds the ceiling for any pattern, including all white.

### Stage 4: Temperature and supply sensing

- ADC readings of the internal sensor and reference, converted with the factory calibration.
- Compare with an external measurement if available; otherwise check plausibility and that it tracks self-heating.
- Thermal derating and low-supply behaviour.
- Soak: a bright pattern (within the ceiling) for 30 minutes with temperature, current and camera brightness logged.

Exit: temperature and supply reported within agreed tolerance; derating engages at the threshold and the camera sees the brightness fall smoothly, with no flicker or steps.

This comes before dithering and the bus because every later stage runs the node harder and for longer, and from here on the node protects itself.

### Stage 5: Colour table and dithering

- 8-bit code to 16-bit linear table. Global scale.
- Implement D1 (sub-frame ring) and D2 (running sigma-delta). Measure both.
- Webcam checks: a slow ramp across the lowest 5 % of brightness is smooth and monotonic; a static dim gradient across the node shows no banding; no flicker stripes at short exposures; colour stays constant as brightness falls.
- Choose the default mode and the curve. Write both into the node model.

Exit: measured brightness versus code follows the intended curve, with effective resolution of at least 10 bits at the low end.

### Stage 6: Bus receive

- Packet receiver: idle detection, header match, DMA capture, CRC.
- `SLOT_DATA` and `LATCH` from the controller emulator, starting at 1 Mbit/s.
- Webcam check: the emulator sends known pictures (single LEDs, gradients, random frames with a checksum pattern) and the camera confirms what is displayed.
- Error injection: corrupted bytes, truncated packets, wrong slot, wrong sequence, noise between packets. The picture must never show bad data.
- Baud sweep up to 3 Mbit/s with error counts. Oscillator discipline. Repeat cold and hot (use the node's own heat).
- Sustained streaming at the target frame rate while refreshing LEDs: no dropped frames, refresh rate unaffected.

Exit: an error-free hour of streaming at the highest reliable baud rate, across the temperature range. That baud rate becomes the system's number.

### Stage 7: Bus transmit

- Driver-enable control, preamble, telemetry reply to a polled latch, identity reply to `PING`.
- Logic analyser: turnaround time, driver-enable margins on both sides of the reply.
- Emulator checks reply contents against debug-channel ground truth.

Exit: 100,000 polled frames with no missing or corrupt replies and no disturbance to the display.

### Stage 8: Identity, settings and discovery

- Unique id, `SET_SLOT` with flash storage, settings page with power-cut safety (cut power from the supply during writes, many times).
- `IDENTIFY` patterns (camera-checked).
- `DISCOVER`, `MUTE`, `UNMUTE_ALL`. Single node first. Then with the extra nodes on the chain: repeated discovery runs must find every node every time, and the round statistics should match the expected collision rate.

Exit: 1,000 discovery runs on a multi-node chain with no missed or phantom nodes.

### Stage 9: Robustness and test mode

- Comms-loss fade. Behaviour through brown-out, slow power ramps, and hot-plugging the bus.
- Anhad's test sequence (red, blue, green, white fade, temperature report), camera-verified frame by frame.
- Reset-cause reporting. Stack and timing margins recorded.

Exit: no sequence of power or bus abuse leaves the node lit incorrectly or unresponsive.

### Stage 10: Performance and soak

- Full-rate streaming with polling for 12 hours, varied content, temperature cycling from its own heat.
- All counters, the camera's periodic spot checks and the current log go into the final report.

Exit: zero unexplained errors.

### Stage 11: Bus bootloader (if adopted)

- Bootloader, update over RS-485, verification, fallback on a corrupt image, power cut during update.

Exit: 100 consecutive updates of the multi-node chain, including deliberately interrupted ones, with every node recovering.

## 7.5 Outputs of the run

- The firmware, tagged per stage.
- The regression suite and rig tools, reusable as the production test for every node that comes off the line.
- The measured node model (LED positions, wire order, colour curve, current model) for the app.
- The measured system parameters: baud rate, refresh rate, dither depth, reply timing, current per channel, idle current.
- A devlog that explains every choice with data.

## 7.6 Before the run can start

1. Answers to the **ask** items in 7.2.
2. The rig scripts in `rig/` (written at the start of the run, stage 0).
3. A go-ahead to write code. As of December 2026 the instruction is planning only.
