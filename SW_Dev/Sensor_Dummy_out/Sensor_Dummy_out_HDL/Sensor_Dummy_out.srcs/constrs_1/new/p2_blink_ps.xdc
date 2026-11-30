# PMOD P2 on the TEBF0818, through U33 (SN74AVC4T774), see p2_blink_ps.v
# FPGA side of U33 is FMC_VADJ (1.8 V, hence LVCMOS18). The P2 side is 3.3V_PER,
# so EX_IO5-8 come out at 3.3 V.
set_property PACKAGE_PIN W9 [get_ports ex_io5]   ;# B65_T0, P2-7,  sensor clock
set_property PACKAGE_PIN H2 [get_ports ex_io6]   ;# B65_T1, P2-8,  framesync
set_property PACKAGE_PIN P9 [get_ports ex_io7]   ;# B65_T2, P2-9,  DATAVAL
set_property PACKAGE_PIN K5 [get_ports ex_io8]   ;# B65_T3, P2-10, data bit

set_property PACKAGE_PIN E7 [get_ports dir1]     ;# B66_T2, U33 DIR1 -> EX_IO8
set_property PACKAGE_PIN D2 [get_ports dir2]     ;# B66_T1, U33 DIR2 -> EX_IO7
set_property PACKAGE_PIN G4 [get_ports dir3]     ;# B66_T0, U33 DIR3 -> EX_IO6
set_property PACKAGE_PIN C7 [get_ports dir4]     ;# B66_T3, U33 DIR4 -> EX_IO5

set_property IOSTANDARD LVCMOS18 [get_ports {ex_io5 ex_io6 ex_io7 ex_io8 dir1 dir2 dir3 dir4}]
