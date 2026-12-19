# Central Controller Power Supervisor & Host Bridge MCU Architecture

**Component**: `U_MCU1` on `CentralController` PCB  
**Part Number**: STMicroelectronics `STM32G431CBU6` (`32-bit ARM Cortex-M4` w/ hardware `UCPD1` USB-PD PHY, LCSC `C529355`)  
**Programming / Debug Interfaces**: `Tag-Connect TC2030` (`J_SWD1`: `PA13`/`PA14` SWDIO/SWCLK) & Debug UART Header (`J_DBG1`: `PA2` `MCU_TX_DEBUG`)

---

## 1. Role of `U_MCU1` (`STM32G431CBU6`)

Switching from earlier candidate MCUs (`ESP32-C5`, `PY32F003F18U6`) and standalone PD ICs (`HUSB238A` / `TPS25751D`) to **`STM32G431CBU6`** unifies USB-PD 3.1 negotiation and system power supervision into one controller:

1. **Immediate Cold-Boot Wake-Up & Native USB-PD Negotiation (`UCPD1` + Dead-Battery `Rd`)**:
   - Regardless of which input port is plugged in first (`J_USBC_PD1`, `J_XT1`, `J_5V_EXT1`, or `J_USBC_DATA1`), passive HV Schottky ORing (`D_LDO_OR1` `+48V_XT60` and `D_LDO_OR2` `+5V_FPGA` of `DFLS2100-7` into `U_3V3_BUCK1` `TPSM5601R5SRDAR`, backed by low-drop 5 V ideal diodes `U_SYS_OR1..3` `MAX40203AUK+T` into `+5V_FPGA`) brings up `+3.3V_ALWAYSON` and wakes `U_MCU1` immediately while `U_BUCK1` stays hardware-disabled (`BUCK_EN` held LOW by `100 kΩ` pull-down).
   - For dead-battery USB-C PD cold boot (`J_USBC_PD1` alone): when `+3.3V_ALWAYSON = 0 V`, `U_TPD1` (`TPD4S480RUKR`, `VPWR = 0`) asserts internal `Rd` via `RPD_G1/RPD_G2` (`PD_C_CC1/2`) and `U_PD_IDEAL1` (`EN` tied directly to `ANODE` `+48V_USB_PD`) turns on `Q_PD1` autonomously to feed `U_3V3_BUCK1`. Once `3.3 V` rises, `U_TPD1` releases internal `Rd` and `U_MCU1` sustains `Rd` via hardware dead-battery pins `PA9`/`PA10` (`UCPD1_DBCC1/DBCC2`, tied directly to `PB6`/`PB4` `PD_CC1/PD_CC2`) until firmware enables active `UCPD1` `Rd` and calls `HAL_PWREx_DisableUCPDDeadBattery()`.
   - Monitors `PD_FLT_N` (`PB9`) and USB 2.0 FS `PD_USB_DP/DM` (`PA12`/`PA11`).
2. **Tri-Source Power Arbitration & Back-Feed Prevention**:
   - Arbitrates `BUCK_EN` (`PA7` -> `U_BUCK1` `LM5137F-Q1`) across XT60, USB-PD (`U_PD_IDEAL1` handles forward conduction & `< 1 µs` reverse blocking autonomously in hardware), and `J_5V_EXT1` while monitoring `PD_VBUS_SENSE` (`PA3`), `VBUS_XT60_SENSE` (`PB1`), `EXT_5V_SENSE` (`PA1`), and `EXT_5V_FAULT` (`PA4` <- `U_SAFE1` `LTC4365DDB`).
   - Full source-arbitration rules and plug-in order scenarios are documented in [`POWER_MANAGEMENT_FLOWCHART.md`](../LEDJacket_PCB/CentralController/POWER_MANAGEMENT_FLOWCHART.md).
3. **Output Current Telemetry & Dynamic Voltage Scaling (DVS)**:
   - Samples `LED_IOUT_SENSE` (`PB11`, fed by `U_CURR1` `ACS772ECB-250U-PFF-T` through a `4.7k`/`10k` divider) plus `+5V_DIRECT_PROTECTED` (`PF0` `5V_LEDS_SENSE`) and `+5V_FPGA` (`PF1` `5V_FPGA_SENSE`).
   - Adjusts `U_BUCK1` (`LM5137F-Q1`, `4.986 V` nominal, `f_SW = 250 kHz`/phase) output voltage directly using internal 12-bit buffered **`DAC1_OUT2` on `PA5`** (`DAC_VOUT` -> `R_DAC1 = 56 kΩ` -> `BUCK_FB`), removing external `U_DAC1`.
4. **FPGA Telemetry & Control Bridge (`Colorlight_i9`)**:
   - Communicates with the `Colorlight_i9` FPGA over `SPI` (`PB12..PB15` `MCU_FPGA_SPI_CS_N/SCK/MISO/MOSI`) with interrupt signaling via `PB2` (`FPGA_INT`), reporting negotiated power budgets, faults, and live current draw so the FPGA can scale global LED brightness (`ABL`).

---

## 2. Verified Pinout & Peripheral Allocation (`U_MCU1` `STM32G431CBU6`)

| Pin | MCU Port | Net Name | Connected Hardware | Divider / Pull / Function |
| :---: | :--- | :--- | :--- | :--- |
| `5` | `PF0` | `5V_LEDS_SENSE` | `+5V_DIRECT_PROTECTED` | `10k / 10k` (`0.500×`) ADC sense of protected 5 V LED bus. |
| `6` | `PF1` | `5V_FPGA_SENSE` | `+5V_FPGA` | `10k / 10k` (`0.500×`) ADC sense of Colorlight i9 logic 5 V rail (`~4.90 V -> 2.45 V`). |
| `9` | `PA1` | `EXT_5V_SENSE` | `J_5V_EXT1` (`MR60PW-M` input) | `68k / 10k` (`0.1282×`, `5 V -> 0.641 V`) detects external 5 V PSU before `LTC4365` turn-on. |
| `10` | `PA2` | `MCU_TX_DEBUG` | `J_DBG1` | Debug UART transmit (`TX`). |
| `11` | `PA3` | `PD_VBUS_SENSE` | `+48V_USB_PD` (`J_USBC_PD1`) | `200k / 10k` (`1/21`, `5 V -> 0.238 V`, `48 V -> 2.286 V`) ADC sense of USB-C `VBUS`. |
| `12` | `PA4` | `EXT_5V_FAULT` | `U_SAFE1` (`LTC4365DDB ~FAULT`) | Active-low fault input when `MR60` input trips OV/UV/reverse protection. |
| `13` | `PA5` | `DAC_VOUT` | `R_DAC1` (`56 kΩ`) -> `BUCK_FB` | Internal `DAC1_OUT2` (12-bit buffered DAC) for `U_BUCK1` DVS trim (`U_DAC1` removed). |
| `14` | `PA6` | `BUCK_PG` | `U_BUCK1` (`LM5137F-Q1 PG1+PG2`) | `10k` PU to `+3.3V_ALWAYSON`; open-drain Power-Good from both phases of `LM5137F-Q1`. |
| `15` | `PA7` | `BUCK_EN` | `U_BUCK1` (`LM5137F-Q1 EN1+EN2`) | `100k` pull-down; enables both phases of the `300 W` dual-phase buck. |
| `17` | `PB1` | `VBUS_XT60_SENSE` | `+48V_XT60` (`J_XT1` `XT60PW-M`) | `200k / 10k` (`1/21`, `48 V -> 2.286 V`) detects XT60 battery / HV PSU voltage. |
| `18` | `PB2` | `FPGA_INT` | `Colorlight_i9` FPGA | Interrupt / handshake line to FPGA. |
| `22` | `PB10` | `MCU_SYS_PG` | `U_SYS_BUCK1` (`TPSM5601R5SRDAR PG`) | `100k` PU to `+3.3V_ALWAYSON`; Power-Good status from `+5V_SYS_BUCK`. |
| `25` | `PB11` | `LED_IOUT_SENSE` | `U_CURR1` (`ACS772ECB-250U-PFF-T`) | `4.7k / 10k` (`0.6803×`) scaled unidirectional `0..250 A` hall current sense (`+5V_ISH_LEDS`). |
| `26..29` | `PB12..15` | `MCU_FPGA_SPI_*` | `Colorlight_i9` FPGA | `CS_N` (`PB12`), `SCK` (`PB13`), `MISO` (`PB14`), `MOSI` (`PB15`) SPI link to FPGA. |
| `31, 32` | `PA9, PA10` | `PD_CC1, PD_CC2` | Tied to `PB6, PB4` (`UCPD1_DBCC1/2`) | Hardware dead-battery passive `Rd` paths; disabled in firmware via `HAL_PWREx_DisableUCPDDeadBattery()`. |
| `33, 34` | `PA11, PA12` | `PD_USB_DM, PD_USB_DP` | `J_USBC_PD1` via `U_TPD1` | Native USB 2.0 FS `D-/D+` device interface on the PD port (`DFU`/telemetry). |
| `37, 38` | `PA13, PA14` | `MCU_SWDIO, MCU_SWCLK` | `J_SWD1` (`TC2030`) | SWD programming & live debug. |
| `39, 44` | `PA15, PB7` | `MCU_I2C_SCL, MCU_I2C_SDA` | `R_SCL_PU1` / `R_SDA_PU1` | Spare `I2C1` bus (`4.7k` pull-ups to `+3.3V_ALWAYSON`; `U_DAC1` removed). |
| `40` | `PB3` | `NC` | Unconnected (`no_connect`) | Freed (`U_PD_IDEAL1` `EN` now tied directly to `ANODE` `+48V_USB_PD`; `R_PD_LS_PD1` removed). |
| `41, 43` | `PB4, PB6` | `PD_CC2, PD_CC1` | `J_USBC_PD1` via `U_TPD1` | Hardware `UCPD1` CC1/CC2 lines protected by `TPD4S480RUKR`. |
| `45` | `PB8` | `MCU_BOOT0` | Boot strap | `10k` pull-down (`BOOT0 = 0` normal Flash boot). |
| `46` | `PB9` | `PD_FLT_N` | `U_TPD1` (`TPD4S480RUKR ~FLT`) | Active-low fault flag from USB-C CC/SBU/VBUS protection IC. |
| *NC* | `PC13..15, PA0, PA8, PB0, PB3, PB5` | — | Unconnected | Reserved / spare pins. |

---

## 3. Firmware Architecture

The Central Controller `STM32G431CBU6` (`U_MCU1`) runs bare-metal (or RTOS-lite) deterministic firmware combining native `UCPD1` USB-PD negotiation (`DBCC1/2` cold-boot handoff), hardware-assisted source arbitration, fast ADC current supervision (`ACS772`), internal `DAC1_OUT2` DVS buck trimming (`PA5`), and SPI communication with the `Colorlight_i9` FPGA:

```mermaid
flowchart LR
    subgraph ISR_P0 ["Priority 0: ADC Watchdog & Faults"]
        ADC_DMA["ADC Continuous Scan<br/>PB11 LED_IOUT_SENSE + PA1 EXT_5V_SENSE +<br/>PA3 PD_VBUS_SENSE + PB1 VBUS_XT60_SENSE + PF0/PF1"]
        OCP_CMP["Over-Current / Fault Check<br/>EXT_5V_FAULT / PD_FLT_N / BUCK_PG"]
        ADC_DMA --> OCP_CMP
        OCP_CMP -- "Limit or Fault" --> ARB_ACT["Drop BUCK_EN (PA7)<br/>Signal FPGA_INT (PB2) -> Throttle ABL"]
    end

    subgraph ISR_P1 ["Priority 1: FPGA SPI Telemetry & Commands"]
        FPGA_SPI["SPI Slave/Master (PB12..15)<br/>Colorlight_i9 + FPGA_INT (PB2)"]
    end

    subgraph BG_LOOP ["Superloop & UCPD1 Stack"]
        PD_SM["UCPD1 (PB4/PB6 + PA9/PA10 DBCC)<br/>DisableUCPDDeadBattery() & PDO Negotiation"]
        ARB_SM["Source Arbiter<br/>(BUCK_EN PA7; LM74700 Autonomous)"]
        DVS_SM["Internal DVS DAC (PA5 DAC1_OUT2)<br/>R_DAC1 (56k) -> LM5137F-Q1 BUCK_FB"]
        PD_SM --> ARB_SM --> DVS_SM
    end
```

### 3.1 Native `UCPD1` USB-PD Negotiation & Source Arbitration (`usb_pd_epr.c`)
1. **Cold-Boot Initialization & Dead-Battery Handoff**:
   - `U_MCU1` is powered from `+3.3V_ALWAYSON` (`U_3V3_BUCK1` `TPSM5601R5SRDAR` fed via `D_LDO_OR1` `+48V_XT60` and `D_LDO_OR2` `+5V_FPGA` — where `+5V_FPGA` is ORed by `U_SYS_OR1..3` `MAX40203AUK+T` from `+5V_SYS_BUCK`, `+5V_USB_DATA`, and `+5V_DIRECT_PROTECTED`).
   - On a pure USB-C PD cold boot (`+3.3V_ALWAYSON = 0 V`), `U_TPD1` (`TPD4S480`, `VPWR = 0`) asserts internal `Rd` via `RPD_G1/RPD_G2` (`PD_C_CC1/2`) and `U_PD_IDEAL1` (`EN` tied directly to `ANODE`) turns on `Q_PD1` autonomously so VBUS powers `D_LDO_OR1` -> `U_3V3_BUCK1` -> `U_MCU1`. As `+3.3V_ALWAYSON` rises, `U_TPD1` releases its internal `Rd` and closes its CC pass FETs; STM32G431's hardware dead-battery resistors on `PA9/PA10` (`UCPD1_DBCC1/2` tied to `PB6/PB4`) hold `Rd` without glitching VBUS until firmware initializes `UCPD1` active `Rd` and calls `HAL_PWREx_DisableUCPDDeadBattery()` (`PWR->CR3 |= PWR_CR3_UCPD1_DBDIS`).
   - Hardware `100 kΩ` pull-down `R_BUCK_EN_PD1` guarantees `BUCK_EN = 0` (`PA7`) throughout reset.
2. **PDO Evaluation & Contract Selection**:
   - When a USB-C source attaches (`PD_CC1`/`PD_CC2` on `PB6`/`PB4` via `TPD4S480RUKR`), the internal `UCPD1` stack evaluates advertised Source PDOs (SPR $5\text{V}..20\text{V}$ and EPR up to $48\text{V} @ 5\text{A} = 240\text{W}$):
     - **$240\text{W}$ EPR (`48V @ 5A`)** $\rightarrow$ `P_budget` set for EPR buck operation (`LM5137F-Q1` supports up to `300 W` / `60 A @ 5 V` when fed by an unconstrained XT60 battery).
     - **$140\text{W}$ EPR (`28V @ 5A`) / $100\text{W}$ SPR (`20V @ 5A`) / $65\text{W}$ SPR (`20V @ 3.25A`)** $\rightarrow$ caps `ABL_GLOB_SCALE` in FPGA telemetry to keep input draw within the negotiated PD brick limit.
     - **$5\text{V}$ USB-C Host / Laptop**: Do **not** pull power via `U_BUCK1` (`BUCK_EN = 0`); laptop remains a data host (`PD_USB_DP/DM` `PA11/PA12`), and if an XT60 battery is present or hot-plugged, `U_PD_IDEAL1` hardware reverse-blocks `Q_PD1` automatically.
   - If `EXT_5V_SENSE` (`PA1`) shows an active `J_5V_EXT1` (`MR60PW-M`) supply and `EXT_5V_FAULT` (`PA4`) is deasserted, `U_MCU1` enforces **MR60 priority** (`BUCK_EN = 0`).
3. **Soft-Start & EPR Keep-Alive**:
   - Only after `VBUS_XT60_SENSE` (`PB1`), `PD_VBUS_SENSE` (`PA3`), `EXT_5V_SENSE` (`PA1`), and `PD_FLT_N` (`PB9`) clear all interlocks (see [`POWER_MANAGEMENT_FLOWCHART.md`](../LEDJacket_PCB/CentralController/POWER_MANAGEMENT_FLOWCHART.md)) does firmware assert `BUCK_EN = 1` (`PA7`), checking `BUCK_PG` (`PA6`).
   - In EPR mode ($>20\text{V}$), the firmware maintains periodic USB-PD 3.1 `SourceKeepAlive` messaging over `UCPD1`.

### 3.2 Output Current Monitoring & Hardware Clamp (`buck_monitor.c`)
- **`ADC` Continuous Scan Mode**:
  - Samples `LED_IOUT_SENSE` (`PB11`, fed by `U_CURR1` `ACS772ECB-250U-PFF-T` scaled by `4.7k / (4.7k + 10k) = 0.6803×` across `0..250 A`), `PD_VBUS_SENSE` (`PA3`), `VBUS_XT60_SENSE` (`PB1`), `EXT_5V_SENSE` (`PA1`), `5V_LEDS_SENSE` (`PF0`), and `5V_FPGA_SENSE` (`PF1`), calibrated against internal `VREFINT`.
- **Two-Stage Over-Current Protection**:
  - **Soft Warning ($I_{\text{out}} > 0.90 \times I_{\text{limit}}$)**: Signals the FPGA via `FPGA_INT` (`PB2`) / SPI telemetry so `ABL` steps down `GLOB_SCALE`.
  - **Hard Emergency**: If over-current persists or `PD_FLT_N`/`EXT_5V_FAULT`/`!BUCK_PG` asserts, firmware immediately commands `GLOB_SCALE` reduction and drops `BUCK_EN` (`PA7`) to protect the upstream source.

### 3.3 Dynamic Voltage Scaling (DVS) Closed-Loop Controller (`dvs_controller.c`)
The addressable RGB LEDs regulate current using internal linear constant-current sinks ($V_{F,R} \approx 1.9\text{V}$, $V_{F,G} \approx 2.9\text{V}$, $V_{F,B} \approx 3.1\text{V}$), requiring only $\sim 3.40\text{V}–3.50\text{V}$ compliance at each node.
- **The Heat Problem at Fixed 5.0V**: Supplying a static $+5.0\text{V}$ forces the internal linear sinks to dissipate $(5.0\text{V} - V_F) \times I_{\text{LED}}$ as heat into the garment.
- **The Cable Sag Constraint**: Under heavy load, the tail node experiences $V_{\text{tail}} = V_{\text{buck}} - \Delta V_{\text{chain\_sag}}$.
- **Hardware Margin Control (Internal `DAC1_OUT2` on `PA5` -> `DAC_VOUT` -> `R_DAC1 56 kΩ` -> `BUCK_FB`)**:
  - `U_MCU1` adjusts `U_BUCK1` (`LM5137F-Q1`, `f_SW = 250 kHz` per phase) output voltage across the target operating window (`4.986 V` nominal / stepped down toward $\ge 3.5\text{ V}$ when lightly loaded) by writing DAC codes directly to integrated **`DAC1` Channel 2 (`PA5`)** injected through `R_DAC1 = 56 kΩ` into `BUCK_FB` (external `U_DAC1` removed).
- **Closed-Loop DVS Algorithm**:
  1. **Input Telemetry**: Reads minimum tail node voltage $V_{\text{min,tail}}$ from the `Colorlight_i9` FPGA over `SPI` (`PB12..15`).
  2. **Target Headroom Setpoint**: $V_{\text{target,tail}} = 3.50\text{V}$ (configurable).
  3. **Error Calculation & Step Integration**:
     $$e(t) = V_{\text{target,tail}} - V_{\text{min,tail}}$$
     - If $e(t) > 0$: Step $V_{\text{buck}}$ UP cleanly.
     - If $e(t) < -50\text{ mV}$: Step $V_{\text{buck}}$ DOWN gently with debounce to avoid hunting.
  4. **Fast Feedforward & Under-Voltage Boost**:
     - Boost $V_{\text{buck}}$ immediately on sharp `LED_IOUT_SENSE` (`PB11`) current steps or `UV_WARN` flags, while slew-limiting downward transitions to avoid inductor/capacitor ringing.

---

## 4. FPGA Telemetry Link (`U_MCU1` <-> `Colorlight_i9`)

`U_MCU1` exchanges power status (`VBUS_MV`, `IBUS_MAX_MA`, `LED_IOUT_SENSE`, active input source flags, `5V_LEDS_SENSE`, `5V_FPGA_SENSE`, fault flags) and receives minimum tail-node voltage `VMIN_TAIL_MV` + `ABL_GLOB_SCALE` with the `Colorlight_i9` FPGA over `SPI` (`PB12..PB15`, interrupt line `FPGA_INT` `PB2`). A separate transmit-only UART (`PA2` `MCU_TX_DEBUG` -> `J_DBG1`) provides live serial diagnostics.

---

## 5. Power & Protection Firmware Safety Rules (`STM32G431CBU6` / `U_MCU1`)

> **CRITICAL HARDWARE-ASSISTED SAFETY INTERLOCKS**: `U_PD_IDEAL1` (`LM74700QDBVRQ1`) provides autonomous forward conduction (`EN=ANODE`) and `< 1 µs` unidirectional blocking on `+48V_USB_PD`, while `U_BUCK1` and `J_5V_EXT1` (`Q1..Q4`) share `+5V_DIRECT_PROTECTED`, and `+48V_XT60` must be protected against brownout oscillation. Follow the full sequence in [`POWER_MANAGEMENT_FLOWCHART.md`](../LEDJacket_PCB/CentralController/POWER_MANAGEMENT_FLOWCHART.md):

1. **Enable Active `UCPD1` `Rd` and Disable Dead-Battery `Rd` After Boot (`HAL_PWREx_DisableUCPDDeadBattery()`)**:
   - Upon waking from USB-C PD cold start, initialize `UCPD1` active `Rd` on `PB4/PB6` and immediately call `HAL_PWREx_DisableUCPDDeadBattery()` (`PWR->CR3 |= PWR_CR3_UCPD1_DBDIS`) per ST AN5225 so `PA9/PA10` (`DBCC1/2`) stop loading `CC1/CC2` with parallel passive pull-downs before PD communication begins.
2. **Maintain Hardware Safe-Off During Boot (`BUCK_EN = 0`)**:
   - `PA7` (`BUCK_EN`) has an external `100 kΩ` pull-down (`R_BUCK_EN_PD1`). Firmware must sample `PD_VBUS_SENSE` (`PA3`), `VBUS_XT60_SENSE` (`PB1`), `EXT_5V_SENSE` (`PA1`), `EXT_5V_FAULT` (`PA4`), and `PD_FLT_N` (`PB9`) before asserting `BUCK_EN = 1`.
3. **Never Enable `U_BUCK1` (`BUCK_EN = 1`) While Direct `5 V` (`J_5V_EXT1`) Is Active**:
   - If `EXT_5V_SENSE` (`PA1`) detects an active `MR60PW-M` external 5 V supply and `EXT_5V_FAULT` (`PA4`) is HIGH (no fault), keep `BUCK_EN = 0` so `LM5137F-Q1` and `J_5V_EXT1` cannot fight on `+5V_DIRECT_PROTECTED`. Configure `PA1` with an ADC Analog Watchdog (`AWD`) so `BUCK_EN` drops in `< 10 µs` on hot-plug (beating `LTC4365`'s startup debounce).
4. **Treat `5 V` USB-C Host/Laptop Attachments Strictly as Data + Logic Wake-Up**:
   - If `PD_VBUS_SENSE` (`PA3`) $\approx 5\text{ V}$ (`UCPD1` attached to a laptop or non-PD 5 V port), keep `BUCK_EN = 0` unless an independent XT60 battery (`>= 14 V`) is driving `+48V_XT60`. Whenever `+48V_XT60 > 5 V`, `U_PD_IDEAL1` hardware reverse-blocks `Q_PD1` automatically, protecting the laptop while `STM32G431` enumerates on `PA11/PA12`.
