`timescale 1ns / 1ps
//////////////////////////////////////////////////////////////////////////////////
// Company:
// Engineer:
//
// Create Date: 09/25/2026 03:52:30 PM
// Design Name:
// Module Name: p2_blink_ps
// Project Name:
// Target Devices:
// Tool Versions:
// Description: Puts the dummy_AISC110C signals on PMOD P2 of the TEBF0818, timed
//              like the sensor: CLK_IO, with framesync / DATAVAL / data changing
//              on its rising edge (sampled on the next one).
//                ex_io5 (P2-7)  = sensor clock (CLK_IO, forwarded through an ODDRE1)
//                ex_io6 (P2-8)  = framesync    (gpio[0])
//                ex_io7 (P2-9)  = DATAVAL      (mux_data_valid_o)
//                ex_io8 (P2-10) = data bit, pseudo-random (PRBS-31) while DATAVAL
//                                 is high, 0 otherwise
//
// Dependencies:
//
// Revision:
// Revision 0.05 - data bit is PRBS-31 instead of a fixed dummy_data bit
// Revision 0.04 - blink removed, P2 pins only
// Revision 0.03 - moved to EX_IO5-8, EX_IO1-4 only go to the carrier CPLD
// Revision 0.02 - dummy sensor signals out
// Revision 0.01 - File Created
// Additional Comments:
//   EX_IO5-8 go through U33 (SN74AVC4T774) on the TEBF0818, one DIR line per
//   channel, DIR high = FPGA -> P2:
//     channel  FPGA pin   P2 net   DIR pin
//     A4/B4    W9  B65_T0  EX_IO5   DIR4  C7  B66_T3
//     A3/B3    H2  B65_T1  EX_IO6   DIR3  G4  B66_T0
//     A2/B2    P9  B65_T2  EX_IO7   DIR2  D2  B66_T1
//     A1/B1    K5  B65_T3  EX_IO8   DIR1  E7  B66_T2
//   EX_IO1-4 (P2-1..4) only connect to the carrier CPLD, so the FPGA can't drive them.
//
//   p2_clk is pl_clk0, the clock dummy_AISC110C runs on (its clk_out is just
//   clk_in passed through), so it is the sensor clock that gets forwarded.
//   framesync / DATAVAL / data bit are re-registered in the IOBs. They come out
//   one clock later than the dummy drives them and line up with ex_io5 at the pins.
//   With CLK_INVERT = 0, ex_io5 is in phase with the internal clock, so the other
//   three change on its rising edge (good for looking at it on a scope).
//   With CLK_INVERT = 1, the rising edge is mid-bit, so a receiver can sample on it.
//
//////////////////////////////////////////////////////////////////////////////////


module p2_blink_ps #(
    parameter integer CLK_INVERT = 0    // 1 = forward an inverted clock (rising edge mid-bit)
    )(
    (* X_INTERFACE_INFO = "xilinx.com:signal:clock:1.0 p2_clk CLK" *)
    (* X_INTERFACE_PARAMETER = "FREQ_HZ 100000000" *)
    input wire p2_clk,
    input wire [3:0] sens_gpio,         // dummy_AISC110C gpio, [0] = framesync
    input wire sens_dataval,            // dummy_AISC110C mux_data_valid_o
    output wire ex_io5,                 // sensor clock
    output wire ex_io6,                 // framesync
    output wire ex_io7,                 // DATAVAL
    output wire ex_io8,                 // pseudo-random data bit
    output wire dir1,                   // U33 DIR for EX_IO8
    output wire dir2,                   // U33 DIR for EX_IO7
    output wire dir3,                   // U33 DIR for EX_IO6
    output wire dir4                    // U33 DIR for EX_IO5
    );
    // all four U33 channels FPGA -> P2
    assign dir1 = 1'b1;
    assign dir2 = 1'b1;
    assign dir3 = 1'b1;
    assign dir4 = 1'b1;

    // PRBS-31 (x^31 + x^28 + 1): repeats every 2^31-1 clocks, ~21 s at 100 MHz
    reg [30:0] prbs = 31'h2B5E9C47;     // any non-zero seed; a mixed one avoids long runs at start
    always @(posedge p2_clk) prbs <= {prbs[29:0], prbs[30] ^ prbs[27]};

    // ---- dummy sensor signals out ----
    (* IOB = "TRUE" *) reg fsync_q   = 1'b0;
    (* IOB = "TRUE" *) reg dataval_q = 1'b0;
    (* IOB = "TRUE" *) reg databit_q = 1'b0;

    always @(posedge p2_clk) begin
        fsync_q   <= sens_gpio[0];
        dataval_q <= sens_dataval;
        databit_q <= sens_dataval & prbs[30];   // like the sensor's data lines: 0 outside DATAVAL
    end

    assign ex_io6 = fsync_q;
    assign ex_io7 = dataval_q;
    assign ex_io8 = databit_q;

    // Forward the clock with an ODDR instead of routing the clock net to a pin:
    // D1 is driven while C is high, D2 while C is low.
    ODDRE1 #(
        .IS_C_INVERTED  (1'b0),
        .IS_D1_INVERTED (1'b0),
        .IS_D2_INVERTED (1'b0),
        .SIM_DEVICE     ("ULTRASCALE_PLUS"),
        .SRVAL          (1'b0)
    ) clk_fwd (
        .Q  (ex_io5),
        .C  (p2_clk),
        .D1 (CLK_INVERT ? 1'b0 : 1'b1),
        .D2 (CLK_INVERT ? 1'b1 : 1'b0),
        .SR (1'b0)
    );
endmodule
