# Initialises the PS over JTAG (clocks, including pl_clk0 that the whole PL design
# runs on) and loads the PL bitstream. No FSBL or app needed.
#
# The APU has to be visible on JTAG (`targets` lists PSU / APU). On this board it
# showed up with nothing booted, after the hw_server had been connected a moment.
#
# Usage:
#   source /tools/Xilinx/Vivado/2024.2/settings64.sh
#   xsdb run_on_board.tcl

set here [file dirname [file normalize [info script]]]
set hdl  $here/Sensor_Dummy_out_HDL
set bit  $hdl/Sensor_Dummy_out.runs/impl_1/zusys_wrapper.bit
set psu  $hdl/Sensor_Dummy_out.gen/sources_1/bd/zusys/ip/zusys_zynq_ultra_ps_e_0_0/psu_init.tcl

connect
if {[catch {targets -set -nocase -filter {name =~ "APU*"}}]} {
    puts "JTAG targets:\n[targets]"
    error "APU not visible on JTAG. Set the TEBF0818 to JTAG boot mode and power-cycle."
}
source $psu
# PS-GTR lane 3 never locks over JTAG (its refclk isn't running without the Trenz
# FSBL), and nothing in this design uses it, so drop that one lock poll.
set ::psu_resetout_init_data [string map {"mask_poll 0XFD40E3E4 0x00000010" ""} $::psu_resetout_init_data]

# No `rst -system` here: outside JTAG boot mode it can drop the APU off the JTAG
# chain again. Power-cycle the board if you need a clean start.

# PL bitstream
targets -set -nocase -filter {name =~ "PL"}
fpga -file $bit

# PS init: MIO, clocks (pl_clk0 = 100 MHz), DDR, then open the PS-PL interface
targets -set -nocase -filter {name =~ "APU*"}
configparams force-mem-access 1
psu_init
after 1000
psu_ps_pl_isolation_removal
after 1000
psu_ps_pl_reset_config
catch {psu_protection}
configparams force-mem-access 0

puts "PS initialised and [file tail $bit] loaded"
