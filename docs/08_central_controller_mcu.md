# 8. Central Controller MCU (STM32G474)

The supervisor. It is not in the video path. It decides whether the LED supply may be on and how much current the jacket may draw, and tells the FPGA.

## 8.1 What exists

`CentralControllerFirmware/` is an STM32CubeMX project for the STM32G474CB with these peripherals already configured: ADC1 (several inputs), DAC1, I2C2, SPI1, USART3 with driver-enable (the auxiliary RS-485 bus), UCPD1 with the ST USB-PD library, USB device (CDC class), CORDIC, timers. It targets the IAR toolchain. `main.c` is still essentially generated code.

The power hardware it supervises is documented in the parent repository (`docs/CENTRAL_CONTROLLER_POWER_DESIGN.md` and the power management flowchart beside the schematic). Those are the reference for sequencing; where they disagree with the schematic, the schematic wins.

## 8.2 Responsibilities

| Area | Job |
| :--- | :--- |
| Power source arbitration | Know which inputs are present: USB-PD on the power port, the XT60 high-voltage input, direct 5 V on the MR60, and the data port's 5 V (which can run the logic but not the LEDs) |
| USB-PD | Negotiate the best contract available, up to 48 V at 5 A, renegotiate when the source changes, and survive a source that only offers 5 V |
| Buck control | Enable and disable the LED buck, soft-start it, watch its power-good, and set its output through the DAC trim if voltage adjustment is used |
| Measurement | LED rail current (the Hall sensor), LED rail voltage, input voltages, the 5 V logic rail, board temperature |
| Power budget | Turn the active source into an allowed LED current. Publish it to the FPGA as a scale limit, and tighten it in real time if measured current approaches the limit |
| Protection | Over-current, over-temperature, input under-voltage, buck fault, PD fault: reduce, then blank, then switch the buck off, in that order, with defined recovery |
| FPGA link | SPI master to the FPGA's register block; services the interrupt line |
| Torso IMU | Read the LSM6DSV16X. Deferred until the display path works |
| Auxiliary RS-485 bus | Ports `X1-X5`. Reserved for the arm IMU boards, which are stalled. Left idle |
| Service USB | The power port's full-speed USB enumerates as a serial device when plugged into a computer: logs, settings, and firmware update |

## 8.3 Structure

A small set of cooperating state machines on a 1 kHz tick, no operating system:

```
 fast loop (ADC-driven, 10 kHz or more):  current and voltage sampling, hard over-current trip
 1 kHz tick:   power state machine   ─ source present? contract? buck allowed? soft-start, run, fault, recover
               budget calculator     ─ allowed amps from source and temperature; scale limit for the FPGA
               FPGA link             ─ one fixed-size SPI exchange per tick
 100 Hz:       PD policy, thermal model, logging
 background:   USB-PD stack, service USB, settings
```

### Power state machine (outline)

`OFF` → `LOGIC_ONLY` (some 5 V source, LED supply not allowed) → `NEGOTIATING` → `SOFT_START` (FPGA scale forced to zero, buck enabled, rail checked) → `RUN` (budget published) → `LIMITING` (measured current over budget: scale tightened) → `FAULT` (buck off, reason latched, retry policy per reason).

Rules:
- The LED buck is never enabled while the FPGA reports a non-zero scale. Start dark, then ramp.
- Any loss of the FPGA link for more than a few ticks while in `RUN` is treated as a fault: the supervisor cannot see what the jacket is displaying, so it falls back to a conservative fixed budget.
- A change of source (charger unplugged, battery attached) drops to `LIMITING` with the new budget first, and only then switches paths.

### Budget

`allowed LED current = min(source power x converter efficiency / rail voltage, converter rating, thermal limit) - margin`

The FPGA applies it as the global scale ceiling. The phone reads the same number from `SYS_STATUS` and shapes the picture to fit, so in normal operation the supervisor's limit is never the thing that acts.

Because the scale is applied one frame late at worst, the supervisor also has an analog-speed backstop: the fast loop trips to `FAULT` and disables the buck if current exceeds a hard threshold for longer than the hardware can tolerate.

### Adjustable LED rail voltage

The DAC feeds the buck's feedback network, so the LED rail can be lowered below 5 V. Lower voltage reduces the heat dissipated in the LEDs' own current regulators. The node telemetry reports each node's supply, so the supervisor could hold the lowest node just above the LEDs' minimum. This is an optimisation with real risk (too low and the far end of a chain drops out), so the plan is: fixed 5 V in the first version, measure headroom from telemetry, and decide later. **Open.**

## 8.4 FPGA link register map (sketch)

Fixed-length SPI exchange, MCU as master, once per millisecond and on interrupt.

| MCU to FPGA | FPGA to MCU |
| :--- | :--- |
| Power state, fault flags | Host connected, streaming, frame rate |
| Scale limit (0 to 255), emergency blank bit | Scale in force |
| Supply source, contract voltage and current | Lowest node supply voltage and hottest node temperature from telemetry |
| Measured LED current, rail voltage, input voltage, board temperature | Pending bytes for the MCU from the host (`MCU_PASS`) |
| Firmware version, reply bytes for the host | Gateware version |

The same block, with a CRC, in both directions. If either side sees bad CRCs or silence, it assumes the other is down and acts conservatively.

## 8.5 Build and project setup

| Item | Plan |
| :--- | :--- |
| Configuration source | Keep STM32CubeMX and the `.ioc` file as the pin and peripheral configuration. It already contains the USB-PD stack set-up, which is tedious to reproduce by hand |
| Toolchain | Switch the project's generator from IAR to CMake with `arm-none-eabi-gcc`, so it builds with free tools on any machine and in automated runs. This is a setting in CubeMX followed by "generate code", and has to be done on a machine with CubeMX installed. **Not done: needs Anhad or a session on his computer** |
| PlatformIO | Possible (`ststm32` platform with the STM32Cube framework), but PlatformIO brings its own copy of the HAL and does not manage the USB-PD middleware, which fights with CubeMX-generated trees. Recommendation: CMake for this one target. PlatformIO stays the tool for the node. **Open** if Anhad prefers PlatformIO everywhere |
| Programming | SWD header on the board with any ST-Link or CMSIS-DAP probe; later, USB firmware update through the service port |
| Application code | In its own directories, outside the generated files' user sections as far as possible, so regenerating from CubeMX never destroys work |

## 8.6 Verification

- **Host-side unit tests** for the state machines and budget arithmetic, compiled natively, driven by recorded or synthetic sensor traces: every transition, every fault, every source change.
- **Hardware-in-the-loop** on the real board with a programmable PD source or a set of chargers, an electronic load on the LED rail in place of the jacket, and a current probe. The same autonomous loop as the node run ([document 9](09_autonomous_development.md)): the agent sets a source and a load, reads the supervisor's report over the service port, and checks behaviour and timing against a logic analyser.
- **Fault injection:** pull the charger mid-load, step the load past the limit, short the rail through a limited load, hold the FPGA in reset, heat the board.
- The LEDs are connected only after the supervisor passes with the electronic load.

## 8.7 Stages

1. Build with free tools; blink; service USB serial up.
2. ADC chain calibrated against bench instruments.
3. Power state machine with the buck into an electronic load, fixed 5 V input path first.
4. USB-PD negotiation across a range of chargers, including 5 V only and EPR.
5. Budget and limiting loop with the FPGA link (FPGA can be simulated by a second microcontroller or a PC SPI adapter until gateware exists).
6. Faults and recovery.
7. Service port features, settings storage, firmware update.
8. Later: torso IMU, auxiliary bus.
