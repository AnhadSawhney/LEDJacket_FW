# Test Rig Tooling

Host-side Python for the autonomous development runs. Empty until the first run starts.

Planned contents:

| Module | Purpose |
| :--- | :--- |
| `camera/` | Webcam capture with locked settings, dark-frame subtraction, LED position calibration, per-LED brightness and colour, flicker and banding detection |
| `probe/` | SWD flashing and reset, the firmware debug channel |
| `supply/` | Bench supply or power monitor control and logging |
| `bus/` | Controller emulator over a USB RS-485 adapter: frames, latch, polls, commands, discovery, error injection |
| `la/` | Logic analyser capture and timing measurements |
| `tests/` | The pytest regression suite, one file per stage |

Plans: [node development run](../docs/07_triangle_node_development_run.md), [autonomous development approach](../docs/09_autonomous_development.md).
