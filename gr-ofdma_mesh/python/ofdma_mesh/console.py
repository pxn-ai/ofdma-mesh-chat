#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Console output for an OFDMA mesh station (or the Fake Air hub).

The station console prints, with the station's clock:
  * every log line of the Mesh PHY or the MAC (log port),
  * a one-line summary for every PHY status message (status port), with the
    link test counters when a Link Test block feeds the stats port,
  * a one-line summary for every MAC status report (mac port).
"""

import threading
import time

import pmt
from gnuradio import gr

FS = 1.92e6  # sample rate of the mesh (the PHY's clock in its status)


def _py(msg):
    try:
        return pmt.to_python(msg)
    except Exception:  # pragma: no cover - unknown PMT types
        return None


def heard_text(sinr_db, frames_since, me, max_age=50):
    """'0:25.1dB 2:24.3dB' for the stations heard in the last max_age frames."""
    return " ".join(
        "%d:%.1fdB" % (i, sinr_db[i])
        for i in range(len(sinr_db))
        if i != me and 0 <= frames_since[i] < max_age
    )


def status_text(st, ts=None, rate_mbps=None):
    """One line from a PHY status dict (and optionally link test stats)."""
    me = int(st.get("station", st.get("station_id", -1)))
    role = str(st.get("state", "?"))
    coord = int(st.get("coord", st.get("coord_id", -1)))
    if role == "synced":
        role += " to %d" % coord
    if st.get("half_duplex"):
        role += " (half duplex)"
    heard = heard_text(list(st.get("sinr_db") or []), list(st.get("frames_since") or []), me)
    line = "%s | D=%d cfo=%+.0f Hz | hears %s" % (
        role,
        int(st.get("echo_delay", -1)),
        float(st.get("cfo_hz", 0.0)),
        heard or "nobody",
    )
    if ts:
        # an empty dict travels as PMT nil and comes back as None
        c = ts.get("counters") or {}
        rx = " ".join("%s:%d" % (k, v) for k, v in sorted((ts.get("rx_by_src") or {}).items()))
        line += " | sent %d rx %s fail %d bad %d" % (
            c.get("sent", 0),
            rx or "-",
            c.get("failed", 0),
            c.get("corrupt", 0),
        )
    if rate_mbps is not None:
        line += " %.2f Mb/s in" % rate_mbps
    return line


def mac_text(rep):
    """One line from a MAC status report (the MAC block's mac_status port)."""
    phy = rep.get("phy") or {}
    state = str(phy.get("state", "?"))
    if state == "synced":
        state += " to %d" % int(phy.get("coord", -1))
    mode = state + (", half duplex" if rep.get("half_duplex") else ", full duplex")
    if rep.get("asking_half_duplex"):
        mode += " (asking for half)"
    links = []
    for l in rep.get("links") or ():
        if not l.get("up"):
            continue
        sinr = l.get("sinr_db")
        links.append("%d:%s mcs %s/%s" % (
            l.get("station", -1),
            "?" if sinr is None else "%.1fdB" % sinr,
            l.get("mcs_in", "-"),
            l.get("mcs_out", "-"),
        ))
    c = rep.get("stats") or {}
    line = "%s | links %s | messages in %d, sent %d, failed %d | TBs in %d, lost %d | queued %d B" % (
        mode,
        ", ".join(links) or "none",
        c.get("rx_sdu", 0),
        c.get("sdu_done", 0),
        c.get("sdu_failed", 0),
        c.get("rx_tb", 0),
        c.get("rx_tb_fail", 0),
        rep.get("queued_bytes", 0),
    )
    if rep.get("errors"):
        line += " | %d INTERNAL ERRORS" % rep["errors"]
    return line


def air_status_text(d):
    """One line from a Fake Air hub status dict."""
    present = "".join(str(i) if p else "." for i, p in enumerate(d.get("present") or []))
    powered = "".join("^" if p else "x" for p in d.get("powered") or [])
    return "air %.1f s (%.2fx real time) stations present [%s] antennas [%s] waits %d" % (
        d.get("air_seconds", 0.0),
        d.get("speed", 0.0),
        present,
        powered,
        d.get("waits", 0),
    )


class station_console(gr.basic_block):
    """Prints a station's PHY log lines and a status line to the console.

    Also prints the Fake Air hub's log and status when connected to the hub.
    Every line starts with the station's (or the air's) own clock, like
    "[st2 t=12.500s] synced to 0 | ...", so lines of several stations can be
    compared.

    Connect the MAC's mac_status port to the mac port for a MAC line every
    few seconds.

    Args:
        prefix: extra text in front of every line ("" = none)
        show_log: print the PHY log lines
        show_status: print a line for every status message
    """

    def __init__(self, prefix="", show_log=True, show_status=True):
        gr.basic_block.__init__(self, name="station_console", in_sig=None, out_sig=None)
        self.prefix = (str(prefix) + " ") if prefix else ""
        self.show_log = bool(show_log)
        self.show_status = bool(show_status)
        self._lock = threading.Lock()
        self._stats = None  # latest link test stats
        self._stats_time = None  # when they arrived
        self._shown = None  # (time, bits_received) of the stats in the last status line
        for p in ("log", "status", "stats", "mac"):
            self.message_port_register_in(pmt.intern(p))
        self.set_msg_handler(pmt.intern("log"), self._on_log)
        self.set_msg_handler(pmt.intern("status"), self._on_status)
        self.set_msg_handler(pmt.intern("stats"), self._on_stats)
        self.set_msg_handler(pmt.intern("mac"), self._on_mac)

    def _say(self, text):
        print(self.prefix + text, flush=True)

    def _on_log(self, msg):
        if self.show_log:
            self._say(pmt.symbol_to_string(msg) if pmt.is_symbol(msg) else str(msg))

    def _on_mac(self, msg):
        rep = _py(msg)
        if isinstance(rep, dict) and self.show_status:
            self._say("[mac%d t=%.3fs] %s" % (int(rep.get("station", -1)), float(rep.get("time", 0.0)),
                                              mac_text(rep)))

    def _on_stats(self, msg):
        ts = _py(msg)
        if isinstance(ts, dict):
            with self._lock:
                self._stats, self._stats_time = ts, time.monotonic()

    def _on_status(self, msg):
        st = _py(msg)
        if not isinstance(st, dict) or not self.show_status:
            return
        if "air_seconds" in st:  # a Fake Air hub status
            self._say("[air t=%.3fs] %s" % (float(st["air_seconds"]), air_status_text(st)))
            return
        with self._lock:
            ts, ts_time = self._stats, self._stats_time
        rate = None
        if ts is not None:
            bits = (ts.get("counters") or {}).get("bits_received", 0)
            if self._shown is not None and ts_time > self._shown[0]:
                rate = max(0, bits - self._shown[1]) / (ts_time - self._shown[0]) / 1e6
            if self._shown is None or ts_time > self._shown[0]:
                self._shown = (ts_time, bits)
        t = float(st.get("samples", 0)) / FS
        self._say("[st%d t=%.3fs] %s" % (int(st.get("station", -1)), t, status_text(st, ts, rate)))
