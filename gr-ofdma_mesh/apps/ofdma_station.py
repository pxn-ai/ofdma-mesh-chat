#!/usr/bin/env python3
#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""One OFDMA mesh station: E200 radio (real or fake) + mesh PHY + LDPC decoder.

The flowgraph is identical for real and fake radios; only the e200_radio block
changes. With --link-test the station sends numbered test blocks to every other
station and checks what it receives (a PHY test without the MAC). With --mac it
runs the MAC (reliable and unreliable messages, link adaptation, half duplex
when needed) and apps such as the chat app connect to it over ZeroMQ on
port 56100 + station id (see mac_client.py).

    # on the Fake Air (start ofdma_fake_air.py first)
    ofdma_station.py --id 0 --radio fake --link-test
    ofdma_station.py --id 1 --radio fake --mac

    # on a real ANTSDR E200
    ofdma_station.py --id 0 --radio real --uri ip:192.168.1.10 --mac
"""

import argparse
import json
import os
import signal
import sys
import threading
import time

import pmt
from gnuradio import gr

try:
    from gnuradio import ofdma_mesh
    from gnuradio.ofdma_mesh.link_test import link_test
except ImportError as e:  # pragma: no cover
    sys.exit("gr-ofdma_mesh is not installed or not on PYTHONPATH: %s" % e)


class log_collector(gr.basic_block):
    """Prints the PHY's log lines with the station's clock and keeps them for the report."""

    def __init__(self, prefix, echo=True, t0=None):
        gr.basic_block.__init__(self, name="log_collector", in_sig=None, out_sig=None)
        self.prefix = prefix
        self.echo = echo
        self.t0 = t0 if t0 is not None else time.time()
        self.lines = []
        self._lock = threading.Lock()
        self.message_port_register_in(pmt.intern("log"))
        self.set_msg_handler(pmt.intern("log"), self._log)

    def _log(self, msg):
        line = pmt.symbol_to_string(msg) if pmt.is_symbol(msg) else str(msg)
        t = time.time()
        with self._lock:
            self.lines.append((t, line))
            if len(self.lines) > 20000:
                del self.lines[:10000]
        if self.echo:
            print("%s %7.2fs %s" % (self.prefix, t - self.t0, line), flush=True)

    def take(self):
        with self._lock:
            return list(self.lines)


class station_flowgraph(gr.top_block):
    def __init__(self, args):
        gr.top_block.__init__(self, "OFDMA mesh station %d" % args.id)
        self.t0 = time.time()
        self.radio = ofdma_mesh.e200_radio(
            mode=args.radio,
            station_id=args.id,
            uri=args.uri,
            fc=args.fc,
            fs=ofdma_mesh.frame.FS,
            rf_bandwidth=args.rf_bandwidth,
            tx_attenuation_db=args.tx_att,
            rx_gain_mode=args.rx_gain_mode,
            rx_gain_db=args.rx_gain,
            buffer_size=args.rx_buffer,
            tx_buffer_size=args.tx_buffer,
            hub_host=args.hub,
            hub_base_port=args.base_port,
        )
        self.phy = ofdma_mesh.mesh_phy(
            station_id=args.id,
            half_duplex=args.half_duplex,
            allow_coordinator=not args.never_coordinator,
            listen_time=args.listen,
            echo_delay=args.echo_delay,
            max_echo_delay=args.max_echo_delay,
            # the MAC runs its timers on the PHY status messages
            status_interval=0.1 if args.mac else 0,
            fc=args.fc,
        )
        self.dec = ofdma_mesh.tb_decoder(args.ldpc_iterations)
        self.logs = log_collector("[station %d]" % args.id, echo=not args.quiet, t0=self.t0)
        self.test = None
        self.mac = None

        self.connect(self.radio, self.phy)
        self.connect(self.phy, self.radio)
        self.msg_connect((self.phy, "rx_job"), (self.dec, "job"))
        self.msg_connect((self.phy, "log"), (self.logs, "log"))
        # the radio's own underflow/overflow flags: the PHY measures its loop delay
        # again at once instead of waiting for its echo to drift away
        self.slips = None
        if args.radio == "real" and args.slip_watch:
            self.slips = ofdma_mesh.slip_watch(uri=self.radio.uri)
            self.msg_connect((self.slips, "control"), (self.phy, "control"))
            self.msg_connect((self.slips, "log"), (self.logs, "log"))
        if args.mac:
            hd = "on" if args.half_duplex else args.duplex
            self.mac = ofdma_mesh.mac(
                station_id=args.id,
                depth=2,
                app_port=args.app_port,
                app_host=args.app_host,
                half_duplex=hd,
                status_interval=1.0,
            )
            for a, b in (("tick", "tick"), ("rx_ctrl", "rx_ctrl"), ("status", "status"),
                         ("tb_reject", "reject"), ("stats", "phy_stats")):
                self.msg_connect((self.phy, a), (self.mac, b))
            self.msg_connect((self.dec, "pdu"), (self.mac, "pdu"))
            self.msg_connect((self.dec, "fail"), (self.mac, "fail"))
            self.msg_connect((self.mac, "tx_tb"), (self.phy, "tx_tb"))
            self.msg_connect((self.mac, "phy_ctrl"), (self.phy, "control"))
            self.msg_connect((self.mac, "log"), (self.logs, "log"))
        else:
            self.test = link_test(
                station_id=args.id,
                mcs=args.mcs,
                dest=args.dest,
                enabled=args.link_test,
                keep_records=args.report is not None,
            )
            self.msg_connect((self.phy, "tick"), (self.test, "tick"))
            self.msg_connect((self.phy, "tb_reject"), (self.test, "reject"))
            self.msg_connect((self.dec, "pdu"), (self.test, "pdu"))
            self.msg_connect((self.dec, "fail"), (self.test, "fail"))
            self.msg_connect((self.test, "tx_tb"), (self.phy, "tx_tb"))


def status_dict(s):
    return {
        k: getattr(s, k)
        for k in (
            "state",
            "station_id",
            "coord_id",
            "frame_no",
            "cfo_hz",
            "echo_delay",
            "echo_error",
            "tx_on",
            "half_duplex",
            "active_mask",
            "sinr_db",
            "frames_since",
            "frames_rx",
            "frames_tx",
            "ctrl_ok",
            "ctrl_fail",
            "jobs",
            "tb_sent",
            "sync_losses",
            "sync_searches",
            "sync_slips",
            "radio_slips",
            "echo_remeasures",
            "samples",
        )
    }


def delay_text(st):
    """Loop delay, plus the slips seen so far when there were any."""
    t = "D=%d" % st["echo_delay"]
    if st.get("radio_slips") or st.get("echo_remeasures"):
        t += " (radio slips %d, re-measured %d)" % (st.get("radio_slips", 0), st.get("echo_remeasures", 0))
    return t


def status_line(tb, st, ts, prev):
    me = st["station_id"]
    heard = " ".join(
        "%d:%.1fdB" % (i, st["sinr_db"][i])
        for i in range(len(st["sinr_db"]))
        if i != me and 0 <= st["frames_since"][i] < 50
    )
    c = ts["counters"]
    rx = " ".join("%s:%d" % (k, v) for k, v in sorted(ts["rx_by_src"].items()))
    rate = ""
    if prev is not None:
        dt = max(1e-6, time.time() - prev[0])
        rate = " %.2f Mb/s in" % ((c["bits_received"] - prev[1]) / dt / 1e6)
    role = st["state"]
    if role == "synced":
        role += " to %d" % st["coord_id"]
    return "%s | %s cfo=%+.0f Hz | hears %s | sent %d rx %s fail %d bad %d%s" % (
        role,
        delay_text(st),
        st["cfo_hz"],
        heard or "nobody",
        c["sent"],
        rx or "-",
        c["failed"],
        c["corrupt"],
        rate,
    )


def mac_line(st, rep, prev):
    """One status line of a station running the MAC."""
    me = st["station_id"]
    role = st["state"]
    if role == "synced":
        role += " to %d" % st["coord_id"]
    if rep.get("half_duplex"):
        role += " (half duplex%s)" % (", asking" if rep.get("asking_half_duplex") else "")
    links = []
    for l in rep["links"]:
        if not l["up"]:
            continue
        links.append("%d:%sdB mcs %s/%s" % (
            l["station"],
            "?" if l["sinr_db"] is None else "%.1f" % l["sinr_db"],
            "-" if l["mcs_in"] is None else l["mcs_in"],
            l["mcs_out"],
        ))
    c = rep["stats"]
    rate = ""
    if prev is not None:
        dt = max(1e-6, time.time() - prev[0])
        rate = " %.1f kb/s in" % ((c.get("rx_bytes", 0) - prev[1]) * 8 / dt / 1e3)
    return "%s | %s | links %s | sdu rx %d done %d failed %d | tb rx %d fail %d | queued %d B%s" % (
        role,
        delay_text(st),
        ", ".join(links) or "none",
        c.get("rx_sdu", 0),
        c.get("sdu_done", 0),
        c.get("sdu_failed", 0),
        c.get("rx_tb", 0),
        c.get("rx_tb_fail", 0),
        rep.get("queued_bytes", 0),
        rate,
    )


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--id", type=int, required=True, help="station id 0..4 (also its sub-band)")
    ap.add_argument("--radio", choices=("real", "fake"), default="fake")
    ap.add_argument("--uri", default="ip:192.168.1.10", help="E200 IIO context (real radio)")
    ap.add_argument("--fc", type=float, default=2.45e9)
    ap.add_argument("--rf-bandwidth", type=float, default=2.0e6)
    ap.add_argument("--tx-att", type=float, default=10.0, help="TX attenuation dB (real radio)")
    ap.add_argument("--rx-gain", type=float, default=40.0, help="RX gain dB (real radio)")
    ap.add_argument("--rx-gain-mode", default="manual")
    ap.add_argument("--tx-buffer", type=int, default=32768,
                    help="TX IIO buffer samples (real radio); bigger = fewer underflows, longer loop delay")
    ap.add_argument("--rx-buffer", type=int, default=32768,
                    help="RX IIO buffer samples (real radio); bigger = less signal lost on a busy computer")
    ap.add_argument("--buffer", type=int, default=0,
                    help="set both IIO buffers to this many samples (the old single setting)")
    ap.add_argument("--no-slip-watch", dest="slip_watch", action="store_false",
                    help="do not read the radio's underflow/overflow flags")
    ap.add_argument("--realtime", action="store_true",
                    help="ask the OS for real-time priority for GNU Radio's threads (may need permission)")
    ap.add_argument("--hub", default="127.0.0.1", help="Fake Air hub host (fake radio)")
    ap.add_argument("--base-port", type=int, default=55500, help="Fake Air base port")
    ap.add_argument("--half-duplex", action="store_true", help="ask for half duplex (the whole network switches while any station asks)")
    ap.add_argument("--never-coordinator", action="store_true")
    ap.add_argument("--listen", type=float, default=1.0, help="seconds to listen before coordinating")
    ap.add_argument("--echo-delay", type=int, default=-1, help="known loop delay (-1 = measure)")
    ap.add_argument("--max-echo-delay", type=int, default=229376,
                    help="loop delay search range in samples (raised to fit big IIO buffers)")
    ap.add_argument("--ldpc-iterations", type=int, default=20)
    ap.add_argument("--link-test", action="store_true", help="send numbered test blocks")
    ap.add_argument("--mac", action="store_true", help="run the MAC (for apps) instead of the link test")
    ap.add_argument("--app-port", type=int, default=-1,
                    help="ZeroMQ port for apps (default 56100 + id, 0 = none)")
    ap.add_argument("--app-host", default="127.0.0.1",
                    help="address apps connect to (0.0.0.0 = from other computers too)")
    ap.add_argument("--duplex", choices=("auto", "on", "off"), default="auto",
                    help="MAC half duplex: auto (when a link needs it), on (always ask), off (never)")
    ap.add_argument("--mcs", type=int, default=9, help="MCS of the test blocks (0..27)")
    ap.add_argument("--dest", type=int, default=ofdma_mesh.frame.BROADCAST, help="destination mask")
    ap.add_argument("--duration", type=float, default=0.0, help="stop after this many seconds")
    ap.add_argument("--print-interval", type=float, default=2.0, help="seconds between status lines")
    ap.add_argument("--report", help="write a JSON report here when stopping")
    ap.add_argument("--quiet", action="store_true", help="do not print PHY log lines")
    ap.add_argument("--gr-log", action="store_true", help="also show GNU Radio's own log output")
    args = ap.parse_args(argv)

    if not 0 <= args.id < ofdma_mesh.frame.MAX_STATIONS:
        ap.error("--id must be 0..4")
    if args.mac and args.link_test:
        ap.error("--mac and --link-test cannot run together")
    if args.app_port < 0:
        args.app_port = 56100 + args.id
    if args.buffer > 0:
        args.tx_buffer = args.rx_buffer = args.buffer
    if args.radio == "real":
        need = ofdma_mesh.loop_delay_range(args.tx_buffer, args.rx_buffer)
        if need > args.max_echo_delay:
            print("[station %d] IIO buffers TX %d RX %d: loop delay search raised to %d samples"
                  % (args.id, args.tx_buffer, args.rx_buffer, need), flush=True)
            args.max_echo_delay = need
    return args


def main(argv=None):
    args = parse_args(argv)
    if not args.gr_log:
        gr.logging().set_default_level(gr.log_levels.warn)

    if args.realtime:
        r = gr.enable_realtime_scheduling()
        print("[station %d] real-time scheduling %s" % (
            args.id, "on" if r == gr.RT_OK else "not allowed (run as admin, or set rtprio in limits.conf on Linux)"),
            flush=True)
    tb = station_flowgraph(args)
    stop = threading.Event()

    def on_signal(*_):
        stop.set()

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)

    where = ("hub %s:%d" % (args.hub, args.base_port)) if args.radio == "fake" else (
        "%s, IIO buffers TX %d RX %d" % (args.uri, args.tx_buffer, args.rx_buffer))
    if args.mac:
        print("[station %d] %s radio, %s, MAC on, apps at %s" % (
            args.id, args.radio, where,
            ("tcp://%s:%d" % (args.app_host, args.app_port)) if args.app_port else "nowhere (no app port)"),
            flush=True)
    else:
        print(
            "[station %d] %s radio, %s, link test %s (MCS %d, %d-byte blocks)"
            % (
                args.id,
                args.radio,
                where,
                "on" if args.link_test else "off",
                args.mcs,
                ofdma_mesh.nr_tbs_mcs(ofdma_mesh.frame.N_DATA_RE, args.mcs) // 8,
            ),
            flush=True,
        )
    tb.start()
    t_start = time.time()
    next_print = t_start + args.print_interval
    prev = None
    while not stop.is_set():
        now = time.time()
        if args.duration > 0 and now - t_start >= args.duration:
            break
        if args.print_interval > 0 and now >= next_print:
            st = status_dict(tb.phy.status())
            if tb.mac is not None:
                mr = tb.mac.report()
                line = mac_line(st, mr, prev)
                prev = (now, mr["stats"].get("rx_bytes", 0))
            else:
                ts = tb.test.stats()
                line = status_line(tb, st, ts, prev)
                prev = (now, ts["counters"]["bits_received"])
            print("[station %d] %7.2fs %s" % (args.id, now - tb.t0, line), flush=True)
            next_print += args.print_interval
        stop.wait(0.1)

    st = status_dict(tb.phy.status())
    if tb.mac is not None:
        mr = tb.mac.report()
        last = mac_line(st, mr, None)
    else:
        ts = tb.test.stats()
        last = status_line(tb, st, ts, None)
    tb.stop()
    tb.wait()
    t_end = time.time()
    print("[station %d] stopped after %.1f s: %s" % (args.id, t_end - t_start, last), flush=True)

    if args.report:
        rep = {
            "station": args.id,
            "radio": args.radio,
            "pid": os.getpid(),
            "start_wall": t_start,
            "end_wall": t_end,
            "status": st,
            "log": tb.logs.take(),
            "decoded": tb.dec.decoded(),
            "decode_failed": tb.dec.failed(),
        }
        if tb.mac is not None:
            rep["mac"] = mr
        else:
            rep["stats"] = ts
            rep["records"] = tb.test.records()
        tmp = args.report + ".tmp"
        with open(tmp, "w") as f:
            json.dump(rep, f)
        os.replace(tmp, args.report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
