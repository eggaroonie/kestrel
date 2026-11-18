#!/usr/bin/env python3
"""Live view of the sensor while Kestrel_driver runs in probe mode.

    python3 tools/live_view.py              # live image + per-bit activity
    python3 tools/live_view.py --scale 6    # bigger image

Needs Kestrel_driver built with PROBE_MODE 1 and running on the board. Frames come over
JTAG through xsdb (tools/live_frames.tcl), so the JTAG/USB cable has to be connected; it
can stay attached to Vitis while this runs.

Bit panel: every sensor bus bit (D1..D4, b7..b0) over the last --window frames:
    1 = stuck high    0 = stuck low    ~ = toggling
Touch a probe to a line and watch its bit change.

Keys: a = auto-contrast on/off   s = save a snapshot PNG   q / Esc = quit
"""
import argparse
import base64
import collections
import os
import signal
import subprocess
import threading
import time
import tkinter as tk

import numpy as np

WIDTH, HEIGHT = 80, 120
FRAME_BYTES = WIDTH * HEIGHT
MAILBOX_ADDR = 0x01DFFF00               # PROBE_MAILBOX_ADDR in axidma.h
DEFAULT_XSDB = "/tools/Xilinx/Vitis/2024.2/bin/xsdb"
HERE = os.path.dirname(os.path.abspath(__file__))

COLOR = {"1": "#d9534f", "0": "#3a6fd8", "~": "#3c9a4a"}   # stuck high / stuck low / toggling


def upscale(a, k):
    """Nearest-neighbour enlarge by an integer factor (Pillow's NEAREST resize is broken here)."""
    return np.ascontiguousarray(a.repeat(k, axis=0).repeat(k, axis=1))


class FrameReader(threading.Thread):
    """Runs xsdb + live_frames.tcl and keeps the newest frame it reports."""

    def __init__(self, xsdb, mailbox):
        super().__init__(daemon=True)
        cmd = [xsdb, os.path.join(HERE, "live_frames.tcl"), f"0x{mailbox:08X}"]
        print("running:", " ".join(cmd), flush=True)
        # Own process group, so stop() also kills the processes xsdb's wrapper starts.
        self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, bufsize=1,
                                     start_new_session=True)
        self.lock = threading.Lock()
        self.latest = None              # (seq, length, missed_words, pixels or None)
        self.status = "starting xsdb..."

    def run(self):
        for line in self.proc.stdout:
            line = line.rstrip("\n")
            if line.startswith("F "):
                _, seq, length, missed, payload = line.split(" ", 4)
                pixels = None
                if payload != "-":
                    raw = base64.b64decode(payload)
                    if len(raw) == FRAME_BYTES:
                        pixels = np.frombuffer(raw, dtype=np.uint8).reshape(HEIGHT, WIDTH)
                with self.lock:
                    self.latest = (int(seq), int(length), int(missed), pixels)
            elif line.startswith("S "):
                with self.lock:
                    self.status = line[2:]
            elif line.strip():
                print("xsdb:", line, flush=True)    # errors and warnings from xsdb itself
                with self.lock:
                    self.status = line.strip()
        code = self.proc.wait()
        with self.lock:
            self.status = f"xsdb exited (code {code}) - see the terminal"

    def take(self):
        """Newest frame since the last call (or None), and the current status text."""
        with self.lock:
            frame, self.latest = self.latest, None
            return frame, self.status

    def stop(self):
        if self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass


class LiveView:
    def __init__(self, root, reader, args):
        self.root, self.reader, self.args = root, reader, args
        self.auto = args.auto
        self.history = collections.deque(maxlen=args.window)   # per frame: (AND, OR) per bus
        self.frame_times = collections.deque(maxlen=30)
        self.last_frame_time = None
        self.last_pixels = None

        root.title("Kestrel live view")
        root.configure(bg="black")
        # Start with a blank image so the label is sized in pixels (without one, Tk sizes it in characters)
        self.photo = tk.PhotoImage(width=WIDTH * args.scale, height=HEIGHT * args.scale)
        self.image = tk.Label(root, bg="black", image=self.photo)
        self.image.grid(row=0, column=0, rowspan=2, padx=6, pady=6)

        panel = tk.Frame(root)
        panel.grid(row=0, column=1, sticky="n", padx=6, pady=6)
        tk.Label(panel, text=f"bits, last {args.window} frames", font="TkFixedFont").grid(row=0, column=0, columnspan=9)
        for b in range(8):
            tk.Label(panel, text=f"b{7 - b}", font="TkFixedFont").grid(row=1, column=b + 1)
        self.cells = []
        for bus in range(4):
            tk.Label(panel, text=f"D{bus + 1}", font="TkFixedFont").grid(row=bus + 2, column=0, padx=(0, 4))
            row = []
            for b in range(8):
                cell = tk.Label(panel, text=" ", width=3, font="TkFixedFont", fg="white", bg="grey40")
                cell.grid(row=bus + 2, column=b + 1, padx=1, pady=1)
                row.append(cell)
            self.cells.append(row)
        tk.Label(panel, text="1 stuck high   0 stuck low   ~ toggling", font="TkFixedFont").grid(
            row=6, column=0, columnspan=9, pady=(4, 0))

        self.info = tk.Label(panel, text="", font="TkFixedFont", justify="left", anchor="nw")
        self.info.grid(row=7, column=0, columnspan=9, sticky="w", pady=(12, 0))
        self.status = tk.Label(root, text="", font="TkFixedFont", anchor="w", fg="white", bg="black")
        self.status.grid(row=2, column=0, columnspan=2, sticky="we", padx=6, pady=(0, 6))

        root.bind("<Key-a>", lambda e: self.toggle_auto())
        root.bind("<Key-s>", lambda e: self.snapshot())
        root.bind("<Key-q>", lambda e: root.destroy())
        root.bind("<Escape>", lambda e: root.destroy())
        self.message, self.message_time = "", 0.0
        self.tick()

    def note(self, text):
        """Show a short message on the status line for a few seconds."""
        self.message, self.message_time = text, time.monotonic()

    def toggle_auto(self):
        self.auto = not self.auto
        self.note(f"auto-contrast {'on' if self.auto else 'off'}")
        if self.last_pixels is not None:
            self.show_image(self.last_pixels)

    def snapshot(self):
        if self.last_pixels is None:
            self.note("no frame yet")
            return
        from PIL import Image
        path = time.strftime("live_%Y%m%d_%H%M%S.png")
        Image.fromarray(upscale(self.last_pixels, self.args.scale)).save(path)
        self.note(f"saved {os.path.abspath(path)}")

    def show_image(self, pixels):
        img = pixels
        if self.auto:
            lo, hi = int(img.min()), int(img.max())
            if hi > lo:
                img = ((img.astype(np.float32) - lo) * (255.0 / (hi - lo))).astype(np.uint8)
        if self.args.invert:
            img = 255 - img
        big = upscale(img, self.args.scale)
        pgm = b"P5 %d %d 255\n" % (big.shape[1], big.shape[0]) + big.tobytes()
        self.photo = tk.PhotoImage(data=pgm, format="PPM")     # Tk reads PGM natively, no ImageTk needed
        self.image.configure(image=self.photo)

    def update_bits(self, pixels):
        lanes = pixels.reshape(-1, 4)       # byte k of each 32-bit word came from bus D(k+1)
        self.history.append((np.bitwise_and.reduce(lanes, axis=0), np.bitwise_or.reduce(lanes, axis=0)))
        and_all = np.bitwise_and.reduce([h[0] for h in self.history])
        or_all = np.bitwise_or.reduce([h[1] for h in self.history])
        for bus in range(4):
            for b in range(8):
                bit = 7 - b
                if (and_all[bus] >> bit) & 1:
                    state = "1"
                elif not (or_all[bus] >> bit) & 1:
                    state = "0"
                else:
                    state = "~"
                self.cells[bus][b].configure(text=state, bg=COLOR[state])

    def tick(self):
        frame, status = self.reader.take()
        now = time.monotonic()
        if frame is not None:
            seq, length, missed, pixels = frame
            self.frame_times.append(now)
            self.last_frame_time = now
            if pixels is None:
                self.note(f"frame {seq}: DMA returned {length} bytes, expected {FRAME_BYTES}")
            else:
                self.last_pixels = pixels
                self.show_image(pixels)
                self.update_bits(pixels)
                fps = 0.0
                if len(self.frame_times) > 1:
                    fps = (len(self.frame_times) - 1) / (self.frame_times[-1] - self.frame_times[0])
                self.info.configure(text=(f"frame   {seq}\n"
                                          f"view    {fps:5.1f} fps\n"
                                          f"missed  {missed} words\n"
                                          f"min     {pixels.min()}\n"
                                          f"mean    {pixels.mean():.1f}\n"
                                          f"max     {pixels.max()}\n"
                                          f"auto    {'on' if self.auto else 'off'}  (a)"))
        if self.last_frame_time is None:
            text = status
        elif now - self.last_frame_time > 2:
            text = f"no new frame for {now - self.last_frame_time:.0f} s - {status}"
        else:
            text = "live"
        if self.message and now - self.message_time < 4:
            text = f"{text}   |   {self.message}"
        self.status.configure(text=text)
        self.root.after(10, self.tick)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scale", type=int, default=5, help="pixel scale (default 5)")
    ap.add_argument("--window", type=int, default=20, help="frames the bit panel looks back over (default 20)")
    ap.add_argument("--auto", action="store_true", help="start with auto-contrast on")
    ap.add_argument("--invert", action="store_true", help="invert brightness")
    ap.add_argument("--mailbox", type=lambda s: int(s, 0), default=MAILBOX_ADDR,
                    help=f"probe mailbox address (default 0x{MAILBOX_ADDR:08X}, PROBE_MAILBOX_ADDR in axidma.h)")
    ap.add_argument("--xsdb", default=DEFAULT_XSDB, help=f"path to xsdb (default {DEFAULT_XSDB})")
    args = ap.parse_args()
    if args.scale < 1 or args.window < 1:
        ap.error("--scale and --window must be at least 1")

    reader = FrameReader(args.xsdb, args.mailbox)
    reader.start()
    root = tk.Tk()
    # Ctrl+C in the terminal or a kill closes the window normally, so xsdb gets stopped too
    # (it runs in its own process group and wouldn't see the Ctrl+C itself).
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: root.after(0, root.destroy))   # not mid-redraw
    try:
        LiveView(root, reader, args)
        root.mainloop()
    finally:
        reader.stop()


if __name__ == "__main__":
    main()
