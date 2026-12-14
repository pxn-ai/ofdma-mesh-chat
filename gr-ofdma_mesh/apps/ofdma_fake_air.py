#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Fake Air hub: the simulated radio channel between fake ANTSDR E200 stations.

Start this first, then the station flowgraphs with their radio in "fake" mode.

    ofdma_fake_air.py --stations 5
    ofdma_fake_air.py --stations 3 --loss 20 --taps 3        # weaker, more multipath
    ofdma_fake_air.py --stations 2 --no-impairments          # ideal radios

While it runs you can type commands:
    off 2          antenna of station 2 off        on 2     antenna back on
    loss 0 3 90    path loss between 0 and 3 is 90 dB
    status         print the hub state             quit
"""

import argparse
import signal
import sys
import threading
import time

import pmt
from gnuradio import gr

try:
    from gnuradio import ofdma_mesh
    from gnuradio.ofdma_mesh.console import air_status_text
except ImportError as e:  # pragma: no cover
    sys.exit("gr-ofdma_mesh is not installed or not on PYTHONPATH: %s" % e)


class _printer(gr.basic_block):
    """Prints the hub's log lines (and keeps the hub in the flowgraph)."""

    def __init__(self, quiet_status=True):
        gr.basic_block.__init__(self, name="air_printer", in_sig=None, out_sig=None)
        self.quiet_status = quiet_status
        self.message_port_register_in(pmt.intern("log"))
        self.set_msg_handler(pmt.intern("log"), self._log)
        self.message_port_register_in(pmt.intern("status"))
        self.set_msg_handler(pmt.intern("status"), self._status)

    def _log(self, msg):
        print(pmt.symbol_to_string(msg), flush=True)

    def _status(self, msg):
        if self.quiet_status:
            return
        print(format_status(pmt.to_python(msg)), flush=True)


def format_status(d):
    return air_status_text(d)


class hub_flowgraph(gr.top_block):
    def __init__(self, args):
        gr.top_block.__init__(self, "Fake Air hub")
        self.air = ofdma_mesh.fake_air(
            n_stations=args.stations,
            base_port=args.base_port,
            bind_host=args.bind,
            realtime=not args.fast,
            radius_m=args.radius,
            ppm_max=args.ppm,
            tx_power_dbm=args.tx_power,
            self_isolation_db=args.self_isolation,
            multipath_taps=args.taps,
            extra_loss_db=args.loss,
            impairments=not args.no_impairments,
            seed=args.seed,
            status_interval=args.status_interval,
        )
        self.printer = _printer(quiet_status=args.status_interval <= 0 or not args.verbose)
        self.msg_connect((self.air, "log"), (self.printer, "log"))
        self.msg_connect((self.air, "status"), (self.printer, "status"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stations", type=int, default=5, help="number of stations (1..5)")
    ap.add_argument("--base-port", type=int, default=55500, help="station i uses base+2i and base+2i+1")
    ap.add_argument("--bind", default="*", help='interface to listen on ("*" or "127.0.0.1")')
    ap.add_argument("--radius", type=float, default=2.5, help="stations on a circle of this radius (m)")
    ap.add_argument("--ppm", type=float, default=2.0, help="max oscillator error per station")
    ap.add_argument("--tx-power", type=float, default=-10.0, help="dBm of a full-scale signal")
    ap.add_argument("--self-isolation", type=float, default=30.0, help="TX to own RX coupling loss (dB)")
    ap.add_argument("--taps", type=int, default=2, help="multipath taps (1 = flat)")
    ap.add_argument("--loss", type=float, default=0.0, help="extra loss on every link (dB)")
    ap.add_argument("--no-impairments", action="store_true", help="ideal radios")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--fast", action="store_true", help="run as fast as the stations allow")
    ap.add_argument("--status-interval", type=float, default=2.0, help="seconds between status lines")
    ap.add_argument("--verbose", action="store_true", help="print status lines")
    ap.add_argument("--no-console", action="store_true", help="do not read commands from stdin")
    ap.add_argument("--stdin-commands", action="store_true", help="read commands from stdin even when it is not a terminal")
    ap.add_argument("--gr-log", action="store_true", help="also show GNU Radio's own log output")
    args = ap.parse_args(argv)

    if not args.gr_log:
        gr.logging().set_default_level(gr.log_levels.warn)
    tb = hub_flowgraph(args)
    print(tb.air.describe(), flush=True)
    stop = threading.Event()

    def on_signal(*_):
        stop.set()

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)
    tb.start()

    def console():
        for line in sys.stdin:
            words = line.split()
            if not words:
                continue
            try:
                if words[0] in ("off", "on") and len(words) == 2:
                    tb.air.set_power(int(words[1]), words[0] == "on")
                elif words[0] == "loss" and len(words) == 4:
                    tb.air.set_link_loss_db(int(words[1]), int(words[2]), float(words[3]))
                elif words[0] == "status":
                    s = tb.air.hub_status()
                    print(
                        format_status(
                            {
                                "air_seconds": s.air_seconds,
                                "speed": s.speed,
                                "present": s.present,
                                "powered": s.powered,
                                "waits": s.waits,
                            }
                        ),
                        flush=True,
                    )
                elif words[0] in ("quit", "exit"):
                    stop.set()
                    return
                else:
                    print("commands: off N | on N | loss I J DB | status | quit", flush=True)
            except Exception as e:  # keep the console alive
                print("error:", e, flush=True)

    if not args.no_console and sys.stdin and (sys.stdin.isatty() or args.stdin_commands):
        threading.Thread(target=console, daemon=True).start()
    while not stop.is_set():
        time.sleep(0.2)
    tb.stop()
    tb.wait()
    return 0


if __name__ == "__main__":
    sys.exit(main())
