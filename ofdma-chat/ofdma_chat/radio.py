#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Radio stats for the app's Radio page (no Qt in here).

The station's MAC passes its PHY's receiver stats to the local app every 0.25 s
("radio" messages of the app bridge, see mac.AppBridge): the received band's
spectrum, and per station heard the equalised constellation points, EVM, SINR,
per-subcarrier SNR and channel flatness. They never go over the air.

RadioView turns them, with the MAC's status reports (MCS, throughput, block
errors, sync state), into what the page draws. synth_stats makes the same
messages for the demo mode, which has no radio.
"""

import cmath
import collections
import math

FFT = 128
SB_WIDTH = 12
SB_STRIDE = 14
SB_OFFSET = 2
MAX_STATIONS = 5
FS = 1.92e6
SC_SPACING = FS / FFT  # 15 kHz

QM_NAMES = {2: "QPSK", 4: "16-QAM", 6: "64-QAM", 8: "256-QAM"}


def logical_to_k(lg):
    return lg - 36 if lg < 36 else lg - 35


def subband_k(sb, i):
    """Subcarrier index k (-64..63) of subcarrier i (0..11) of sub-band sb."""
    return logical_to_k(SB_OFFSET + SB_STRIDE * sb + i)


def qam_levels(qm):
    """The amplitude levels of one axis of the NR QAM with qm bits (unit power)."""
    m = 1 << (qm // 2)
    norm = math.sqrt(2.0 * (m * m - 1) / 3.0)
    return [(2 * j - (m - 1)) / norm for j in range(m)]


def mod_name(qm, mcs=None):
    name = QM_NAMES.get(int(qm), "QPSK")
    if mcs is None or mcs >= 31:
        return name + " (control)" if mcs is not None else name
    return "%s · MCS %d" % (name, mcs)


def _f(x, default=None):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(v) or math.isinf(v) else v


class _Peer:
    def __init__(self):
        self.hist = collections.deque(maxlen=120)  # SINR, 4 a second: 30 s
        self.counters = collections.deque(maxlen=12)  # (t, rx_bytes, tx_bytes, tb_ok, tb_fail)
        self.last = None


class RadioView:
    """Keeps the newest radio message, the SINR history of every station and
    the MAC's counters, and builds the Radio page's data."""

    def __init__(self, clock):
        self.clock = clock
        self.msg = None
        self.msg_time = None
        self.peers = collections.defaultdict(_Peer)
        self.frames = collections.deque(maxlen=8)  # (t, frames in the message)

    # --------------------------------------------------------------- input
    def on_radio(self, ev):
        now = self.clock()
        self.msg = ev
        self.msg_time = now
        self.frames.append((now, int(ev.get("frames") or 0)))
        seen = set()
        for lk in ev.get("links") or ():
            st = int(lk.get("src", -1))
            if not 0 <= st < MAX_STATIONS:
                continue
            seen.add(st)
            p = self.peers[st]
            p.last = lk
            p.hist.append(_f(lk.get("sinr_db"), -100.0))
        for st, p in self.peers.items():
            if st not in seen:
                p.hist.append(-100.0)  # a gap: not heard in this interval
                p.last = None

    def on_status(self, links):
        """links: the MAC status report's link table (list of dicts)."""
        now = self.clock()
        for lk in links or ():
            try:
                st = int(lk.get("station"))
            except (TypeError, ValueError):
                continue
            if lk.get("rx_bytes") is None:
                continue
            self.peers[st].counters.append((now, int(lk.get("rx_bytes") or 0), int(lk.get("tx_bytes") or 0),
                                            int(lk.get("tb_ok") or 0), int(lk.get("tb_fail") or 0)))

    # --------------------------------------------------------------- output
    def live(self):
        return self.msg_time is not None and self.clock() - self.msg_time < 2.0

    def _rates(self, p):
        """(rx kbit/s, tx kbit/s, block error % or None) over the last few seconds."""
        c = p.counters
        if len(c) < 2:
            return None, None, None
        a, b = c[max(0, len(c) - 6)], c[-1]
        if b[1] < a[1] or b[3] < a[3]:  # the MAC restarted
            a = c[-2]
            if b[1] < a[1] or b[3] < a[3]:
                return None, None, None
        dt = b[0] - a[0]
        if dt <= 0:
            return None, None, None
        rx = (b[1] - a[1]) * 8 / dt / 1000.0
        tx = (b[2] - a[2]) * 8 / dt / 1000.0
        ok, fail = b[3] - a[3], b[4] - a[4]
        bler = 100.0 * fail / (ok + fail) if ok + fail > 0 else None
        return rx, tx, bler

    def frames_per_second(self):
        if len(self.frames) < 2:
            return None
        dt = self.frames[-1][0] - self.frames[0][0]
        n = sum(f for _, f in list(self.frames)[1:])
        return n / dt if dt > 0 else None

    def view(self, me, names, colors, report=None, mcs_of=None):
        """The page's data. me: this station; names, colors: station -> name and
        colour index; report: the MAC's last status report (phy state etc.);
        mcs_of: station -> (MCS in, MCS out) from the status report."""
        ev = self.msg or {}
        live = self.live()
        report = report or {}
        phy = report.get("phy") or {}
        echo = _f(phy.get("echo_delay"))
        out = {
            "live": live,
            "station": me if me is not None else -1,
            "state": str(phy.get("state") or ""),
            "coordinator": int(phy.get("coord", -1)) if phy.get("coord") is not None else -1,
            "cfoHz": _f(phy.get("cfo_hz"), 0.0),
            "loopDelayUs": echo / FS * 1e6 if echo is not None and echo >= 0 else -1.0,
            "framesPerSec": self.frames_per_second() or 0.0,
            "halfDuplex": bool(report.get("half_duplex")),
        }
        psd = [(_f(v, -100.0)) for v in (ev.get("psd_dbfs") or [])]
        out["psd"] = psd if live else []
        bands = []
        for sb in range(MAX_STATIONS):
            lo, hi = subband_k(sb, 0) + FFT // 2, subband_k(sb, SB_WIDTH - 1) + FFT // 2
            bands.append({"sb": sb, "lo": lo, "hi": hi, "station": sb, "own": sb == me,
                          "name": "You" if sb == me else names.get(sb, "Station %d" % sb),
                          "color": colors.get(sb, sb), "heard": False})
        peers = []
        for st in sorted(self.peers):
            if st == me:
                continue
            p = self.peers[st]
            lk = p.last if live else None
            rx, tx, bler = self._rates(p)
            mi, mo = (mcs_of or {}).get(st, (None, None))
            if lk is None and rx is None:
                continue
            item = {"station": st, "name": names.get(st, "Station %d" % st), "color": colors.get(st, st),
                    "heard": lk is not None, "history": list(p.hist),
                    "rxKbps": -1.0 if rx is None else round(rx, 1),
                    "txKbps": -1.0 if tx is None else round(tx, 1),
                    "bler": -1.0 if bler is None else round(bler, 2),
                    "mcsIn": -1 if mi is None else int(mi), "mcsOut": -1 if mo is None else int(mo)}
            if lk is not None:
                qm = int(lk.get("qm") or 2)
                mcs = int(lk.get("mcs", 31))
                flat = []
                for x, y in lk.get("points") or ():
                    flat.append(round(float(x), 3))
                    flat.append(round(float(y), 3))
                sc = [_f(v, -10.0) for v in (lk.get("sc_snr_db") or [])]
                item.update({
                    "sinr": _f(lk.get("sinr_db"), -100.0), "evmPct": _f(lk.get("evm_pct"), -1.0),
                    "evmDb": _f(lk.get("evm_db"), 0.0), "qm": qm, "mcs": mcs, "mod": mod_name(qm, mcs),
                    "levels": qam_levels(qm), "points": flat, "scSnr": sc,
                    "chan": [_f(v, 0.0) for v in (lk.get("chan_db") or [])],
                    "cfoRes": _f(lk.get("cfo_res_hz"), 0.0), "tau": _f(lk.get("tau"), 0.0),
                    "frames": int(lk.get("frames") or 0), "dataFrames": int(lk.get("data_frames") or 0),
                    "scMin": min(sc) if sc else -10.0, "scMax": max(sc) if sc else -10.0,
                })
                if 0 <= st < MAX_STATIONS:
                    bands[st]["heard"] = True
                    bands[st]["snr"] = sc
            else:
                item.update({"sinr": -100.0, "evmPct": -1.0, "evmDb": 0.0, "qm": 2, "mcs": 31, "mod": "",
                             "levels": qam_levels(2), "points": [], "scSnr": [], "chan": [],
                             "cfoRes": 0.0, "tau": 0.0, "frames": 0, "dataFrames": 0, "scMin": 0, "scMax": 0})
            peers.append(item)
        out["bands"] = bands
        out["peers"] = peers
        return out


# ---------------------------------------------------------------------- demo
def synth_stats(me, sinrs, rng, t=0.0, n_points=160):
    """A radio message like the MAC sends (points already unpacked), for the demo:
    sinrs is station -> SINR in dB of the stations heard."""
    links = []
    psd = [-58.0 + rng.gauss(0, 1.2) for _ in range(FFT)]
    # the PHY's own transmission leaks into its receiver, strongest of all
    for i in range(SB_WIDTH):
        psd[subband_k(me, i) + FFT // 2] = -8.5 + rng.gauss(0, 0.4)
    for st, sinr in sorted(sinrs.items()):
        if sinr is None:
            continue
        sinr = float(sinr) + rng.gauss(0, 0.4)
        qm = 8 if sinr > 24 else 6 if sinr > 17 else 4 if sinr > 10 else 2
        mcs = max(0, min(27, int((sinr + 4) * 0.95)))
        lv = qam_levels(qm)
        sig = 10 ** (-sinr / 20.0) / math.sqrt(2.0)
        pts = []
        rot = rng.gauss(0, 0.01)
        for _ in range(n_points):
            z = complex(rng.choice(lv), rng.choice(lv)) * cmath.exp(1j * rot)
            pts.append((z.real + rng.gauss(0, sig), z.imag + rng.gauss(0, sig)))
        phase = st * 1.7 + 0.15 * t
        chan = [2.2 * math.sin(phase + 0.45 * i) + rng.gauss(0, 0.15) for i in range(SB_WIDTH)]
        sc = [sinr + c * 0.8 + rng.gauss(0, 0.5) for c in chan]
        level = -22.5 - max(0.0, 30.0 - sinr) * 0.55
        for i in range(SB_WIDTH):
            psd[subband_k(st, i) + FFT // 2] = level + chan[i] + rng.gauss(0, 0.3)
        evm = 100 * 10 ** (-sinr / 20.0)
        links.append({"src": st, "frames": 25, "data_frames": 20, "mcs": mcs, "qm": qm,
                      "sinr_db": round(sinr, 2), "evm_pct": round(evm, 2),
                      "evm_db": round(-sinr, 2), "tau": round(rng.gauss(0, 0.3), 1),
                      "cfo_res_hz": round(rng.gauss(0, 6), 1), "sc_snr_db": [round(v, 1) for v in sc],
                      "chan_db": [round(v, 1) for v in chan], "n_points": len(pts), "points": pts})
    return {"op": "radio", "station": me, "time": round(t, 3), "frames": 25,
            "psd_dbfs": [round(v, 1) for v in psd], "links": links, "scale": 64.0}
