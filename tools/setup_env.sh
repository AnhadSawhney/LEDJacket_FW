#!/usr/bin/env bash
# Development environment for LEDJacket firmware and gateware (Linux x64).
# Installs pinned copies of the tools into ./.tools (gitignored). Safe to re-run.
# Windows: see docs/fpga/environment.md for the equivalent manual steps.
set -euo pipefail

OSS_CAD_DATE="2026-12-18"   # YosysHQ/oss-cad-suite-build release tag
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TOOLS="$ROOT/.tools"
mkdir -p "$TOOLS"

# 1. FPGA: yosys, nextpnr-ecp5, Project Trellis, openFPGALoader, iverilog, verilator, cocotb
if [ ! -x "$TOOLS/oss-cad-suite/bin/yosys" ]; then
  f="oss-cad-suite-linux-x64-${OSS_CAD_DATE//-/}.tgz"
  curl -fsSL --retry 4 -o "$TOOLS/$f" \
    "https://github.com/YosysHQ/oss-cad-suite-build/releases/download/${OSS_CAD_DATE}/$f"
  tar -xzf "$TOOLS/$f" -C "$TOOLS"
  rm "$TOOLS/$f"
fi

# 2. MCU: PlatformIO (pulls its own ARM toolchain on first build) and pyOCD for SWD
python3 -m venv "$TOOLS/venv"
"$TOOLS/venv/bin/pip" install --quiet --upgrade pip
"$TOOLS/venv/bin/pip" install --quiet platformio pyocd cocotb pytest numpy opencv-python-headless pyserial

cat > "$TOOLS/env.sh" <<ENV
# source this file:  . .tools/env.sh
source "$TOOLS/oss-cad-suite/environment"
export PATH="$TOOLS/venv/bin:\$PATH"
ENV

echo "Done. Activate with:  . .tools/env.sh"
