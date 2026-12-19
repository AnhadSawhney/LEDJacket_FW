# LEDJacket central controller gateware: ECP5 LFE5U-45F (Colorlight i9), open-source flow.
# Activate the tools first:  . ../.tools/env.sh      (see ../docs/05_fpga_environment.md)

TOP      := top
DEVICE   := --45k --package CABGA381 --speed 6
LPF      := constraints/central_controller.lpf
RTL      := $(shell find rtl -name '*.v' -o -name '*.sv' 2>/dev/null)
CABLE    ?= ft2232
PCB      ?= ../../LEDJacket_PCB
PINMAP   ?= ../../docs/RS485_PORT_FPGA_PINMAP.md

.PHONY: all help constraints sim prog flash clean check-rtl
all: build/$(TOP).bit

help:
	@echo "targets: all (bitstream) | sim | prog (RAM) | flash (SPI flash) | constraints | clean"
	@yosys -V; nextpnr-ecp5 --version 2>&1 | head -1; openFPGALoader -V 2>&1 | head -1

check-rtl:
	@test -n "$(RTL)" || { echo "No gateware sources in rtl/ yet. See ../docs/04_fpga_architecture.md"; exit 1; }

build/$(TOP).json: check-rtl $(RTL)
	@mkdir -p build
	yosys -l build/yosys.log -q -p "synth_ecp5 -top $(TOP) -json $@" $(RTL)

build/$(TOP).config: build/$(TOP).json $(LPF)
	nextpnr-ecp5 $(DEVICE) --json $< --lpf $(LPF) --textcfg $@ --log build/nextpnr.log -q

build/$(TOP).bit: build/$(TOP).config
	ecppack --compress $< $@

sim:
	@test -n "$$(ls sim/test_*.py 2>/dev/null)" || { echo "No testbenches in sim/ yet."; exit 1; }
	cd sim && pytest -q

prog: build/$(TOP).bit
	openFPGALoader -c $(CABLE) $<

flash: build/$(TOP).bit
	openFPGALoader -c $(CABLE) -f $<

constraints:
	python3 ../tools/gen_fpga_constraints.py $(PCB) $(PINMAP) constraints

clean:
	rm -rf build
