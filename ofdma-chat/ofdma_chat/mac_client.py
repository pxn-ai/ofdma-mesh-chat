#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Client for the MAC's ZeroMQ app bridge (see mac.AppBridge).

Apps such as the chat app and the Game Hub run in their own processes and talk
to their station's MAC through this client:

    from gnuradio.ofdma_mesh.mac_client import MacClient

    c = MacClient(port=56100 + station_id, ports=[1])   # receive port 1 only
    ref = c.send(3, b"hello")                           # reliable to station 3
    c.send("all", b"position", port=2, reliable=False, lifetime=0.1)
    for ev in c.events(timeout=0.5):                    # dicts, see below
        if ev["op"] == "rx":
            print(ev["src"], ev["data"])

Events are dicts with an "op" key, as the bridge sends them; "rx" events carry
the payload under "data". The client adds:
    {"op": "connected", "station": 2, "epoch": 1234}   first answer of a MAC
    {"op": "mac_restart", "station": 2, "epoch": 99}   the MAC started again
    {"op": "lost"}                                     no answer for `timeout` s
With radio=True the app also gets the PHY's radio stats every 0.25 s:
    {"op": "radio", "psd_dbfs": [...], "links": [{"src": 1, "sinr_db": 21.3,
     "evm_pct": 8.6, "sc_snr_db": [...], "points": [(i, q), ...], ...}], ...}

The client only needs pyzmq; it does not import GNU Radio.
"""

import collections
import itertools
import json
import queue
import threading
import time

import zmq

DEFAULT_BASE_PORT = 56100


class MacClient:
    def __init__(self, host="127.0.0.1", port=DEFAULT_BASE_PORT, ports=None, name="app",
                 callback=None, heartbeat=2.0, timeout=5.0, radio=False):
        """ports: MAC ports (0..15) whose messages this app receives (None = all).
        callback: called from the client's thread with each event (instead of the queue).
        radio: also receive the radio stats (constellation, EVM, spectrum)."""
        self.addr = "tcp://%s:%d" % (host, port)
        self.ports = None if ports is None else sorted(set(int(p) for p in ports))
        self.name = name
        self.radio = bool(radio)
        self.callback = callback
        self.heartbeat = heartbeat
        self.timeout = timeout
        self.station = None
        self.epoch = None
        self.status = None  # the bridge's last status report
        self.connected = False
        self._q = queue.Queue()
        self._out = collections.deque()
        self._refs = itertools.count(1)
        self._run = True
        self._ctx = zmq.Context.instance()
        self._thread = threading.Thread(target=self._loop, name="mac-client", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------------ API
    def send(self, dest, data, port=0, reliable=True, lifetime=None, ref=None):
        """Queue an SDU for station(s) dest (id, list of ids or "all"); returns its ref.
        The MAC answers with {"op": "queued", "ref": ref, "id": n, "dests": [...]} or
        {"op": "error", "ref": ref, "error": "..."}; later events carry the same ref."""
        if ref is None:
            ref = next(self._refs)
        hdr = {"op": "send", "dest": dest, "port": int(port), "reliable": bool(reliable), "ref": ref}
        if lifetime is not None:
            hdr["lifetime"] = float(lifetime)
        self._out.append((hdr, bytes(data)))
        return ref

    def request_status(self):
        self._out.append(({"op": "status"}, b""))

    def set_half_duplex(self, mode):
        """"auto", "on" or "off"."""
        self._out.append(({"op": "half_duplex", "mode": mode}, b""))

    def events(self, timeout=0.0, limit=100000):
        """Events received so far (waits up to timeout for the first one)."""
        out = []
        try:
            out.append(self._q.get(timeout=timeout) if timeout > 0 else self._q.get_nowait())
        except queue.Empty:
            return out
        while len(out) < limit:
            try:
                out.append(self._q.get_nowait())
            except queue.Empty:
                break
        return out

    def wait_connected(self, timeout=10.0):
        t_end = time.time() + timeout
        while not self.connected and time.time() < t_end:
            time.sleep(0.02)
        return self.connected

    def close(self):
        if self._run:
            self._out.append(({"op": "bye"}, b""))
            time.sleep(0.02)
            self._run = False
            self._thread.join(2.0)

    # ------------------------------------------------------------------ thread
    def _emit(self, ev):
        if self.callback is not None:
            try:
                self.callback(ev)
            except Exception as e:  # pragma: no cover - app bug
                print("MacClient callback failed: %s" % e)
        else:
            self._q.put(ev)

    def _loop(self):
        sock = self._ctx.socket(zmq.DEALER)
        sock.setsockopt(zmq.LINGER, 0)
        sock.setsockopt(zmq.SNDHWM, 100000)
        sock.setsockopt(zmq.RCVHWM, 100000)
        sock.connect(self.addr)
        poller = zmq.Poller()
        poller.register(sock, zmq.POLLIN)
        hello = {"op": "hello", "ports": self.ports, "name": self.name}
        if self.radio:
            hello["radio"] = True
        last_rx = time.time()
        next_hello = 0.0
        try:
            while self._run:
                now = time.time()
                if now >= next_hello:
                    sock.send_multipart([json.dumps(hello).encode(), b""], zmq.NOBLOCK)
                    next_hello = now + self.heartbeat
                if self.connected and now - last_rx > self.timeout:
                    self.connected = False
                    self._emit({"op": "lost"})
                while self._out:
                    hdr, payload = self._out.popleft()
                    try:
                        sock.send_multipart([json.dumps(hdr).encode(), payload], zmq.NOBLOCK)
                    except zmq.Again:
                        self._out.appendleft((hdr, payload))
                        break
                if not dict(poller.poll(5)):
                    continue
                while True:
                    try:
                        frames = sock.recv_multipart(zmq.NOBLOCK)
                    except zmq.Again:
                        break
                    last_rx = time.time()
                    try:
                        ev = json.loads(frames[0].decode())
                    except ValueError:
                        continue
                    payload = frames[1] if len(frames) > 1 else b""
                    op = ev.get("op")
                    if op in ("hello", "status"):
                        if op == "status":
                            self.status = ev
                        st, ep = ev.get("station"), ev.get("epoch")
                        if not self.connected or ep != self.epoch:
                            restarted = self.epoch is not None and ep != self.epoch
                            self.station, self.epoch = st, ep
                            self.connected = True
                            self._emit({"op": "mac_restart" if restarted else "connected",
                                        "station": st, "epoch": ep})
                            if restarted:
                                # the new MAC does not know us yet
                                next_hello = 0.0
                        if op == "hello":
                            continue
                    if op == "rx":
                        ev["data"] = payload
                    elif op == "radio":
                        unpack_radio(ev, payload)
                    self._emit(ev)
        finally:
            sock.close(0)


def unpack_radio(ev, payload):
    """Put each link's constellation points, from the int8 payload of a "radio"
    message, in the link as "points": a list of (i, q) floats."""
    scale = float(ev.get("scale") or 64.0)
    pos = 0
    n_bytes = len(payload)
    for lk in ev.get("links") or ():
        n = int(lk.get("n_points", 0))
        pts = []
        for k in range(n):
            if pos + 2 > n_bytes:
                break
            i = payload[pos] - 256 if payload[pos] > 127 else payload[pos]
            q = payload[pos + 1] - 256 if payload[pos + 1] > 127 else payload[pos + 1]
            pts.append((i / scale, q / scale))
            pos += 2
        lk["points"] = pts
    return ev
