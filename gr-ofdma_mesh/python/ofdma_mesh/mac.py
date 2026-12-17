#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""The OFDMA mesh MAC as a GNU Radio block, with a ZeroMQ bridge for apps.

Connect it between the Mesh PHY and the TB Decoder:

    PHY tick, rx_ctrl, status, tb_reject -> MAC tick, rx_ctrl, status, reject
    PHY stats                            -> MAC phy_stats (optional: radio stats for apps)
    decoder pdu, fail                    -> MAC pdu, fail
    MAC tx_tb                            -> PHY tx_tb
    MAC phy_ctrl                         -> PHY control

Apps reach the MAC in two ways:

* Message ports: app_in takes (dict(dest, port, reliable, lifetime), u8vector);
  app_out gives every received SDU as (dict(src, port, reliable), u8vector) and
  events gives the MAC's events as dicts.
* ZeroMQ (app_port > 0): a ROUTER socket on tcp://app_host:app_port. Every
  message is two frames: a JSON header and a payload (may be empty). See
  mac_client.py for the protocol and a ready client.
"""

import collections
import functools
import json
import math
import threading
import time
import traceback

import pmt
from gnuradio import gr

from .mac_core import MAX_STATIONS, MacConfig, MacCore, QueueFull

FS = 1.92e6  # the PHY's sample clock
DEFAULT_APP_PORT = 56100  # + station id
PROTOCOL = 1
RADIO_SCALE = 64.0  # constellation points go to apps as int8 I/Q pairs, 64 = 1.0

K = {k: pmt.intern(k) for k in (
    "src", "mcs", "dest", "id", "sinr_db", "rx_time", "data_sent", "queue_len", "coord",
    "half_duplex", "samples", "state", "station", "echo_delay", "frames_since", "port",
    "reliable", "lifetime", "reason", "allowed_mask")}


def _long(d, key, default=0):
    v = pmt.dict_ref(d, K[key], pmt.PMT_NIL)
    if pmt.is_integer(v):
        return pmt.to_long(v)
    if pmt.is_uint64(v):
        return int(pmt.to_uint64(v))
    if pmt.is_real(v):
        return int(pmt.to_double(v))
    return default


def _float(d, key, default=None):
    v = pmt.dict_ref(d, K[key], pmt.PMT_NIL)
    if pmt.is_number(v) and not pmt.is_complex(v):
        return pmt.to_double(v)
    return default


def _plain(x):
    """Python containers and numbers only (PMT vectors come back as numpy arrays)."""
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if hasattr(x, "tolist"):  # numpy arrays and scalars
        return _plain(x.tolist())
    if isinstance(x, bytes):
        return x.decode("latin-1")
    return x


def _guarded(handler):
    """A MAC bug must not stop the block's thread: log it and carry on."""

    @functools.wraps(handler)
    def run(self, msg):
        try:
            handler(self, msg)
        except Exception:
            self.errors += 1
            self._log("internal error in %s: %s" % (
                handler.__name__, traceback.format_exc().strip().replace("\n", " | ")))

    return run


def _bool(d, key, default=None):
    v = pmt.dict_ref(d, K[key], pmt.PMT_NIL)
    if pmt.is_bool(v):
        return pmt.to_bool(v)
    return default


class mac(gr.basic_block):
    """OFDMA mesh MAC of one station.

    Args:
        station_id: this station (0..4)
        depth: transport blocks kept waiting in the PHY for its next frames that
            may carry ours (2 = 20 ms ahead; in half duplex just before our turn)
        app_port: TCP port of the ZeroMQ app bridge (-1 = 56100 + station id, 0 = none)
        app_host: address the bridge listens on (127.0.0.1 = this computer only)
        half_duplex: "auto" (the MAC decides), "on" or "off"
        status_interval: seconds between status reports to apps and the status port
    """

    def __init__(self, station_id=0, depth=2, app_port=0, app_host="127.0.0.1",
                 half_duplex="auto", status_interval=1.0):
        gr.basic_block.__init__(self, name="ofdma_mac", in_sig=None, out_sig=None)
        self.station_id = int(station_id)
        self.depth = max(1, int(depth))
        self.status_interval = float(status_interval)
        self._lock = threading.RLock()
        self._logs = collections.deque(maxlen=2000)
        self.now = 0.0  # before the core: setting the duplex mode logs a line
        self.core = MacCore(self.station_id, MacConfig(), log=self._log)
        self.core.set_half_duplex_mode(half_duplex)
        self._outstanding = {}  # TB id -> wall time it went to the PHY
        self._tb_id = 1
        self._phy = {}  # last PHY status (as Python dict)
        self._next_status = 0.0
        self.errors = 0  # internal errors caught (should stay 0)
        self.bridge = None
        app_port = int(app_port)
        if app_port < 0:
            app_port = DEFAULT_APP_PORT + self.station_id
        self.app_port = app_port
        if app_port > 0:
            self.bridge = AppBridge(self, app_host, app_port)

        self._radio = None  # last radio stats (as sent to apps), for report()
        for p in ("tick", "pdu", "fail", "rx_ctrl", "status", "reject", "app_in", "phy_stats"):
            self.message_port_register_in(pmt.intern(p))
        self.set_msg_handler(pmt.intern("tick"), self._on_tick)
        self.set_msg_handler(pmt.intern("pdu"), self._on_pdu)
        self.set_msg_handler(pmt.intern("fail"), self._on_fail)
        self.set_msg_handler(pmt.intern("rx_ctrl"), self._on_ctrl)
        self.set_msg_handler(pmt.intern("status"), self._on_status)
        self.set_msg_handler(pmt.intern("reject"), self._on_reject)
        self.set_msg_handler(pmt.intern("app_in"), self._on_app_in)
        self.set_msg_handler(pmt.intern("phy_stats"), self._on_phy_stats)
        for p in ("tx_tb", "phy_ctrl", "app_out", "events", "log", "mac_status"):
            self.message_port_register_out(pmt.intern(p))

    # ------------------------------------------------------------------ GNU Radio
    def start(self):
        if self.bridge is not None:
            self.bridge.start()
        return True

    def stop(self):
        if self.bridge is not None:
            self.bridge.close()
        return True

    # ------------------------------------------------------------------ Python API
    def send(self, dests, data, port=0, reliable=True, lifetime=None):
        """Queue an SDU (see MacCore.send); returns its id. Raises QueueFull."""
        return self.send_ex(dests, data, port, reliable, lifetime)[0]

    def send_ex(self, dests, data, port=0, reliable=True, lifetime=None):
        """Like send, but returns (id, the station ids it goes to)."""
        with self._lock:
            sid = self.core.send(dests, data, port=port, reliable=reliable, lifetime=lifetime)
            ids = list(self.core.last_send_dests)
        self._flush()
        return sid, ids

    def set_half_duplex_mode(self, mode):
        with self._lock:
            self.core.set_half_duplex_mode(mode)
        self._flush()

    def report(self):
        """Station, PHY and link state as a JSON-friendly dict."""
        with self._lock:
            phy = _plain(self._phy)
            return {
                "errors": self.errors,
                "station": self.station_id,
                "epoch": self.core.epoch,
                "time": round(self.now, 3),
                "phy": {k: phy.get(k) for k in ("state", "coord", "half_duplex", "echo_delay",
                                                 "cfo_hz", "sinr_db", "frames_since")},
                "half_duplex": self.core.network_hd,
                "asking_half_duplex": self.core.hd_request,
                "half_duplex_mode": self.core.hd_mode,
                "links": _plain(self.core.link_table()),
                "stats": _plain(self.core.stats()),
                "queued_bytes": self.core.queued_bytes(),
            }

    def logs(self):
        return list(self._logs)

    # ------------------------------------------------------------------ PHY messages
    def _clock(self, rx_time):
        if rx_time is not None and rx_time > 0:
            t = rx_time / FS
            if t > self.now:
                self.now = t

    @_guarded
    def _on_tick(self, msg):
        tid = _long(msg, "id")
        wall = time.monotonic()
        if _bool(msg, "data_sent", False):
            self._outstanding.pop(tid, None)
        if _long(msg, "queue_len") == 0 and self._outstanding:
            # the PHY holds none of them any more (it re-synchronised or was switched off)
            for k, t0 in list(self._outstanding.items()):
                if wall - t0 > 0.1:
                    del self._outstanding[k]
        # keep TBs only for the next `depth` frames that may carry ours: in half
        # duplex a TB is then built just before our turn, not turns ahead
        target = self.depth
        mask = _long(msg, "allowed_mask", -1)
        if mask >= 0:
            target = bin(mask & ((1 << self.depth) - 1)).count("1")
        with self._lock:
            while len(self._outstanding) < target:
                tb = self.core.build_tb(self.now)
                if tb is None:
                    break
                mcs, dest, payload = tb
                tid = self._tb_id
                self._tb_id += 1
                meta = pmt.make_dict()
                meta = pmt.dict_add(meta, K["mcs"], pmt.from_long(mcs))
                meta = pmt.dict_add(meta, K["dest"], pmt.from_long(dest))
                meta = pmt.dict_add(meta, K["id"], pmt.from_uint64(tid))
                self.message_port_pub(
                    pmt.intern("tx_tb"),
                    pmt.cons(meta, pmt.init_u8vector(len(payload), list(payload))))
                self._outstanding[tid] = wall
        self._flush()

    @_guarded
    def _on_reject(self, msg):
        meta = pmt.car(msg) if pmt.is_pair(msg) else msg
        self._outstanding.pop(_long(meta, "id", -1), None)
        reason = pmt.dict_ref(meta, K["reason"], pmt.PMT_NIL)
        self._log("PHY refused a TB: %s" % (pmt.symbol_to_string(reason) if pmt.is_symbol(reason) else "?"))

    @_guarded
    def _on_ctrl(self, msg):
        self._clock(_long(msg, "rx_time", 0))
        with self._lock:
            self.core.on_ctrl(self.now, _long(msg, "src", -1), _long(msg, "mcs", 31),
                              _long(msg, "dest"), _float(msg, "sinr_db"),
                              _bool(msg, "half_duplex"), _long(msg, "coord", -1))

    @_guarded
    def _on_pdu(self, msg):
        meta = pmt.car(msg)
        self._clock(_long(meta, "rx_time", 0))
        data = bytes(pmt.u8vector_elements(pmt.cdr(msg)))
        with self._lock:
            self.core.on_tb(self.now, _long(meta, "src", -1), _long(meta, "mcs", 0), data)
        self._flush()

    @_guarded
    def _on_fail(self, msg):
        self._clock(_long(msg, "rx_time", 0))
        with self._lock:
            self.core.on_tb_fail(self.now, _long(msg, "src", -1), _long(msg, "mcs", 0))

    @_guarded
    def _on_status(self, msg):
        self._clock(_long(msg, "samples", 0))
        try:
            st = pmt.to_python(msg)
        except Exception:
            st = {}
        with self._lock:
            if isinstance(st, dict):
                self._phy = st
            self.core.on_phy_status(self.now, _bool(msg, "half_duplex"))
            self.core.run_timers(self.now)
        self._flush()
        if self.status_interval > 0 and self.now >= self._next_status:
            self._next_status = self.now + self.status_interval
            rep = self.report()
            self.message_port_pub(pmt.intern("mac_status"), pmt.to_pmt(_pmt_safe(rep)))
            if self.bridge is not None:
                self.bridge.post(dict(rep, op="status"))

    @_guarded
    def _on_phy_stats(self, msg):
        """Radio stats of the PHY's receiver (constellation, EVM, per-subcarrier SNR,
        band spectrum): passed to the local apps that asked for them. They never go
        over the air."""
        try:
            st = pmt.to_python(msg)
        except Exception:
            return
        if not isinstance(st, dict):
            return
        header, payload = radio_message(st, self.station_id, self.now)
        self._radio = header
        if self.bridge is not None:
            self.bridge.post(header, payload)

    # ------------------------------------------------------------------ apps
    @_guarded
    def _on_app_in(self, msg):
        if not pmt.is_pair(msg):
            return
        meta = pmt.car(msg)
        data = bytes(pmt.u8vector_elements(pmt.cdr(msg)))
        dest = pmt.dict_ref(meta, K["dest"], pmt.PMT_NIL)
        if pmt.is_symbol(dest):
            dests = pmt.symbol_to_string(dest)
        elif pmt.is_integer(dest):
            dests = pmt.to_long(dest)
        else:
            try:
                dests = list(pmt.to_python(dest))
            except Exception:
                dests = "all"
        try:
            self.send(dests, data, port=_long(meta, "port"), reliable=bool(_bool(meta, "reliable", True)),
                      lifetime=_float(meta, "lifetime"))
        except (QueueFull, ValueError) as e:
            self._log("app_in: %s" % e)

    def _flush(self):
        with self._lock:
            events = self.core.events()
            req = self.core.phy_requests()
        if req:
            d = pmt.make_dict()
            for k, v in req.items():
                d = pmt.dict_add(d, pmt.intern(k), pmt.to_pmt(v))
            self.message_port_pub(pmt.intern("phy_ctrl"), d)
        for e in events:
            kind = e[0]
            if kind == "rx":
                _, src, port, data, reliable = e
                meta = pmt.make_dict()
                meta = pmt.dict_add(meta, K["src"], pmt.from_long(src))
                meta = pmt.dict_add(meta, K["port"], pmt.from_long(port))
                meta = pmt.dict_add(meta, K["reliable"], pmt.from_bool(reliable))
                self.message_port_pub(pmt.intern("app_out"),
                                      pmt.cons(meta, pmt.init_u8vector(len(data), list(data))))
                if self.bridge is not None:
                    self.bridge.post({"op": "rx", "src": src, "port": port, "reliable": reliable},
                                     data, port=port)
            else:
                d = _event_dict(e)
                self.message_port_pub(pmt.intern("events"), pmt.to_pmt(d))
                if self.bridge is not None:
                    self.bridge.post(d, sdu=d.get("id"))

    def _log(self, line):
        text = "[mac%d t=%.3fs] %s" % (self.station_id, self.now, line)
        self._logs.append((time.time(), text))
        try:
            self.message_port_pub(pmt.intern("log"), pmt.intern(text))
        except Exception:  # pragma: no cover - before the flowgraph runs
            pass


def _event_dict(e):
    kind = e[0]
    if kind == "acked":
        return {"op": "acked", "id": e[1], "dest": e[2]}
    if kind in ("done", "sent"):
        return {"op": kind, "id": e[1]}
    if kind == "failed":
        return {"op": "failed", "id": e[1], "dest": e[2], "reason": e[3]}
    if kind in ("peer_up", "peer_down", "peer_restart"):
        return {"op": kind, "station": e[1]}
    if kind == "duplex":
        return {"op": "duplex", "mode": e[1]}
    return {"op": kind, "args": list(e[1:])}


def _pmt_safe(x):
    """Make a report convertible by pmt.to_pmt (no None, no mixed lists)."""
    if isinstance(x, dict):
        return {str(k): _pmt_safe(v) for k, v in x.items() if v is not None}
    if isinstance(x, (list, tuple)):
        return tuple(_pmt_safe(v) for v in x if v is not None)
    return x


def _num(x, nd=2):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return round(v, nd)


def radio_message(st, station, now=0.0):
    """The PHY's stats dict (see mesh_phy's stats port) as an app message:
    (JSON header, payload). The payload holds every link's constellation points as
    int8 I/Q pairs (value times RADIO_SCALE, so 1.0 is 64), in the order of header["links"]; each link
    says how many points it has."""
    links = []
    blob = bytearray()
    for lk in st.get("links") or ():
        if not isinstance(lk, dict):
            continue
        pts = lk.get("points")
        pts = [] if pts is None else list(pts)
        for z in pts:
            for v in (z.real, z.imag):
                q = int(round(v * RADIO_SCALE))
                blob.append((max(-127, min(127, q))) & 0xFF)
        links.append({
            "src": int(lk.get("src", -1)),
            "frames": int(lk.get("frames", 0)),
            "data_frames": int(lk.get("data_frames", 0)),
            "mcs": int(lk.get("mcs", 31)),
            "qm": int(lk.get("qm", 2)),
            "sinr_db": _num(lk.get("sinr_db")),
            "evm_pct": _num(lk.get("evm_pct")),
            "evm_db": _num(lk.get("evm_db")),
            "tau": _num(lk.get("tau"), 1),
            "cfo_res_hz": _num(lk.get("cfo_res_hz"), 1),
            "sc_snr_db": [_num(v, 1) for v in (lk.get("sc_snr_db") if lk.get("sc_snr_db") is not None else ())],
            "chan_db": [_num(v, 1) for v in (lk.get("chan_db") if lk.get("chan_db") is not None else ())],
            "n_points": len(pts),
        })
    psd = st.get("psd_dbfs")
    header = {
        "op": "radio",
        "station": int(station),
        "time": round(float(now), 3),
        "frames": int(st.get("frames", 0)),
        "psd_dbfs": [_num(v, 1) for v in (psd if psd is not None else ())],
        "links": links,
        "scale": RADIO_SCALE,
    }
    return header, bytes(blob)


class AppBridge:
    """ZeroMQ ROUTER socket that connects apps (chat, games) to the MAC.

    Frames: [identity] JSON header, payload. Requests from an app:
        {"op": "hello", "ports": [1, 2] or null (all), "name": "chat"}   also every 2 s
            add "radio": true to get the radio stats ("radio" below)
        {"op": "send", "dest": 3 | [1, 2] | "all", "port": 1, "reliable": true,
         "lifetime": 0.5, "ref": "anything"}  + payload
        {"op": "status"}            {"op": "half_duplex", "mode": "auto"|"on"|"off"}
        {"op": "bye"}
    Messages to an app:
        {"op": "hello", "station": 2, "epoch": 1234, "protocol": 1}   (answers each hello)
        {"op": "queued", "ref": ..., "id": 17, "dests": [1, 3], "epoch": 1234}
            or {"op": "error", "ref": ..., "error": "..."}
        {"op": "rx", "src": 1, "port": 1, "reliable": true} + payload
        {"op": "acked", "id": 17, "ref": ..., "dest": 3}
        {"op": "failed", "id": 17, "ref": ..., "dest": 3 (-1: every destination), "reason": "..."}
            reasons: "station down" (not heard for 10 s), "station does not hear us"
            (heard, but no feedback from it for 10 s), "station restarted", "too many
            retransmissions", "expired" (unreliable), "no destination"
        {"op": "done", "id": 17, "ref": ...}      every destination has it (reliable;
                                                   not sent when any destination failed)
        {"op": "sent", "id": 17, "ref": ...}      went out completely (unreliable)
        A reliable SDU is finished when each of its dests has "acked" or "failed".
        Events of an SDU go only to the app that sent it.
        {"op": "peer_up"/"peer_down"/"peer_restart", "station": 3}
        {"op": "duplex", "mode": "half"|"full"}
        {"op": "status", ...} every status interval
        {"op": "radio", "station": 2, "frames": 25, "psd_dbfs": [128 bins, -64..63],
         "links": [{"src": 1, "sinr_db", "evm_pct", "evm_db", "mcs", "qm", "sc_snr_db": [12],
                    "chan_db": [12], "cfo_res_hz", "tau", "n_points", ...}], "scale": 64}
            + int8 I/Q constellation points of every link, in order; every stats
            interval of the PHY (0.25 s), only to apps that said "radio": true.
            Local only: nothing of it goes over the air.
    An app that sends nothing for 10 s is forgotten.
    """

    def __init__(self, mac_block, host, port):
        import zmq

        self.zmq = zmq
        self.mac = mac_block
        self.addr = "tcp://%s:%d" % (host, port)
        self.ctx = zmq.Context.instance()
        self.sock = self.ctx.socket(zmq.ROUTER)
        self.sock.setsockopt(zmq.LINGER, 0)
        self.sock.setsockopt(zmq.ROUTER_MANDATORY, 0)
        self.sock.setsockopt(zmq.SNDHWM, 100000)
        self.sock.bind(self.addr)
        self.clients = {}  # identity -> set of ports (None = all)
        self.radio = set()  # identities that want the radio stats
        self.seen = {}  # identity -> last time it sent anything
        self.client_timeout = 10.0  # apps send hello every 2 s
        # SDU id -> [identity, ref, destinations not finished yet, any failed]
        self.owner = {}
        self.out = collections.deque()
        self._run = False
        self._thread = None

    def start(self):
        if self._thread is None:
            self._run = True
            self._thread = threading.Thread(target=self._loop, name="mac-app-bridge", daemon=True)
            self._thread.start()

    def close(self):
        self._run = False
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        try:
            self.sock.close(0)
        except Exception:
            pass

    def post(self, header, payload=b"", port=None, sdu=None):
        """Queue a message for the apps (thread safe)."""
        self.out.append((header, payload, port, sdu))

    # -------------------------------------------------------------- the thread
    def _loop(self):
        while self._run:
            try:
                self._serve()
            except Exception:  # keep serving apps whatever happens
                self.mac.errors += 1
                self.mac._log("app bridge error: %s" % traceback.format_exc().strip().replace("\n", " | "))
            if self._run:
                time.sleep(0.05)

    def _serve(self):
        zmq = self.zmq
        poller = zmq.Poller()
        poller.register(self.sock, zmq.POLLIN)
        while self._run:
            try:
                ready = dict(poller.poll(5))
            except zmq.ZMQError:
                break
            if self.sock in ready:
                while True:
                    try:
                        frames = self.sock.recv_multipart(zmq.NOBLOCK)
                    except zmq.Again:
                        break
                    except zmq.ZMQError:
                        if not self._run:
                            return
                        raise
                    try:
                        self._request(frames)
                    except Exception as e:  # a bad request must not stop the bridge
                        self._reply(frames[0], {"op": "error", "error": "bad request: %s" % e})
            self._send_out()
            now = time.monotonic()
            for ident in [i for i, t in self.seen.items() if now - t > self.client_timeout]:
                # gone without saying bye; its SDUs keep going, their events are dropped
                self.seen.pop(ident, None)
                self.clients.pop(ident, None)
                self.radio.discard(ident)
                for sid in [k for k, v in self.owner.items() if v[0] == ident]:
                    del self.owner[sid]

    def _reply(self, ident, header, payload=b""):
        try:
            self.sock.send_multipart([ident, json.dumps(_plain(header)).encode(), payload],
                                     self.zmq.NOBLOCK)
        except self.zmq.ZMQError:
            pass

    def _request(self, frames):
        ident = frames[0]
        hdr = json.loads(frames[1].decode()) if len(frames) > 1 else {}
        payload = frames[2] if len(frames) > 2 else b""
        op = hdr.get("op")
        self.seen[ident] = time.monotonic()
        if op == "hello":
            # first contact, or the app's heartbeat (every few seconds)
            ports = hdr.get("ports")
            new = ident not in self.clients
            self.clients[ident] = None if ports is None else set(int(p) for p in ports)
            if hdr.get("radio"):
                self.radio.add(ident)
            else:
                self.radio.discard(ident)
            self._reply(ident, {"op": "hello", "station": self.mac.station_id,
                                "epoch": self.mac.core.epoch, "protocol": PROTOCOL})
            if new:
                self._reply(ident, dict(self.mac.report(), op="status"))
        elif op == "send":
            if ident not in self.clients:
                self.clients[ident] = set()
            ref = hdr.get("ref")
            dest = hdr.get("dest", "all")
            if isinstance(dest, list):
                dest = [int(d) for d in dest]
            elif dest != "all":
                dest = int(dest)
            life = hdr.get("lifetime")
            try:
                sid, ids = self.mac.send_ex(dest, payload, port=int(hdr.get("port", 0)),
                                            reliable=bool(hdr.get("reliable", True)),
                                            lifetime=None if life is None else float(life))
            except (QueueFull, ValueError, TypeError) as e:
                self._reply(ident, {"op": "error", "ref": ref, "error": str(e)})
                return
            self._reply(ident, {"op": "queued", "ref": ref, "id": sid, "dests": ids,
                                "epoch": self.mac.core.epoch})
            self.owner[sid] = [ident, ref, set(ids), False]
        elif op == "status":
            self._reply(ident, dict(self.mac.report(), op="status"))
        elif op == "half_duplex":
            self.mac.set_half_duplex_mode(hdr.get("mode", "auto"))
        elif op == "bye":
            self.clients.pop(ident, None)
            self.seen.pop(ident, None)
            self.radio.discard(ident)
        else:
            self._reply(ident, {"op": "error", "error": "unknown op %r" % op})

    def _send_out(self):
        while self.out:
            header, payload, port, sdu = self.out.popleft()
            if sdu is not None:
                own = self.owner.get(sdu)
                if own is None:
                    continue  # sent through the message port or the Python API
                ident, ref, left, _ = own
                op = header.get("op")
                dest = header.get("dest", -1)
                if op in ("acked", "failed") and dest >= 0:
                    left.discard(dest)
                    if op == "failed":
                        own[3] = True
                # finished: "done" follows the last "acked" unless some destination failed
                if op in ("done", "sent") or (op == "failed" and dest < 0) or (
                        op in ("acked", "failed") and not left and own[3]):
                    self.owner.pop(sdu, None)
                self._reply(ident, dict(header, ref=ref), payload)
                continue
            radio = header.get("op") == "radio"
            if radio and not self.radio:
                continue
            data = json.dumps(_plain(header)).encode()
            for ident, ports in list(self.clients.items()):
                if radio and ident not in self.radio:
                    continue
                if port is not None and ports is not None and port not in ports:
                    continue
                try:
                    self.sock.send_multipart([ident, data, payload], self.zmq.NOBLOCK)
                except self.zmq.ZMQError:
                    pass
