# live_frames.tcl - stream the newest probe-mode frame over JTAG.
# Run for you by tools/live_view.py:  xsdb tools/live_frames.tcl <mailbox_addr>
#
# Kestrel_driver (PROBE_MODE 1) posts each new frame in a small mailbox in DDR
# (PROBE_MAILBOX_ADDR in axidma.h): magic, sequence number, frame address, length,
# missed words. This polls the mailbox and prints one line per new frame:
#   F <seq> <len> <missed> <base64 of the 9600 frame bytes, or - if len is wrong>
# and status lines:
#   S <text>

set MAGIC       0x50524F42
set FRAME_BYTES 9600

proc say {s} { puts $s; flush stdout }

if {[llength $argv] != 1} {
    puts "usage: xsdb live_frames.tcl <mailbox_addr>"
    exit 1
}
set mbox [lindex $argv 0]

connect
# Read through the PSU memory view so the A53 keeps running.
if {[catch {targets -set -nocase -filter {name =~ "PSU"}}]} {
    targets -set -nocase -filter {name =~ "*A53*#0"}
}
say "S connected, waiting for frames"

set last    -1
set waiting 0
while {1} {
    if {[catch {mrd -force -value $mbox 5} v]} {
        say "S mailbox read failed: $v"
        after 500
        continue
    }
    lassign $v magic seq addr len missed
    if {$magic != $MAGIC} {
        if {!$waiting} { say "S no probe-mode firmware running (mailbox empty)"; set waiting 1 }
        after 200
        continue
    }
    set waiting 0
    if {$seq == $last} { after 2; continue }
    set last $seq

    if {$len != $FRAME_BYTES} {
        say "F $seq $len $missed -"
        continue
    }
    if {[catch {mrd -force -bin $addr [expr {$FRAME_BYTES / 4}]} data]} {
        say "S frame read failed: $data"
        after 200
        continue
    }
    say "F $seq $len $missed [binary encode base64 $data]"
}
