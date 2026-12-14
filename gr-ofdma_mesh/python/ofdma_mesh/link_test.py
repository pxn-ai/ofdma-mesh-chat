#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Link test traffic for the OFDMA mesh PHY.

link_test keeps the station's transmit queue topped up with numbered transport
blocks whose contents are a known pseudo-random pattern, and checks every block
the decoder delivers. It counts what was sent, what arrived from each station,
what arrived damaged (the pattern did not match), and decoder failures.

Message ports (connect them like this):

    mesh_phy  tick       -> link_test tick
    mesh_phy  tb_reject  -> link_test reject
    tb_decoder pdu       -> link_test pdu
    tb_decoder fail      -> link_test fail
    link_test tx_tb      -> mesh_phy tx_tb
"""

import collections
import random
import struct
import threading
import time

import numpy as np
import pmt
from gnuradio import gr

MAGIC = b"LT"
_HDR = struct.Struct("<2sBBI")  # magic, source, run, sequence number
SEEN_KEEP = 50000  # blocks per source remembered for duplicate detection
HEADER_LEN = _HDR.size  # 8 bytes


def tbs_bytes(mcs):
    """Transport block size in bytes for one 996-RE allocation at this MCS."""
    from gnuradio.ofdma_mesh import frame, nr_tbs_mcs

    return nr_tbs_mcs(frame.N_DATA_RE, int(mcs)) // 8


def make_payload(src, run, seq, nbytes):
    """The bytes of test block seq from station src (run tells process restarts apart)."""
    hdr = _HDR.pack(MAGIC, src & 0xFF, run & 0xFF, seq & 0xFFFFFFFF)
    rng = np.random.default_rng(((src & 0xFF) << 40) | ((run & 0xFF) << 32) | (seq & 0xFFFFFFFF))
    body = rng.integers(0, 256, size=max(0, nbytes - HEADER_LEN), dtype=np.uint8).tobytes()
    return (hdr + body)[:nbytes]


def parse_header(data):
    """(src, run, seq) of a test block, or None if it is not one."""
    if len(data) < HEADER_LEN:
        return None
    magic, src, run, seq = _HDR.unpack_from(data)
    if magic != MAGIC:
        return None
    return src, run, seq


class link_test(gr.basic_block):
    """Sends numbered test transport blocks and checks the received ones.

    Args:
        station_id: this station (0..4)
        mcs: MCS index (0..27) of the blocks sent
        dest: destination bit mask (31 = broadcast)
        depth: transport blocks kept waiting in the PHY queue
        enabled: send test blocks (receiving and checking is always on)
        keep_records: remember the sequence numbers and times of every block
                      (needed for the delivery report; costs a little memory)
        stats_interval: seconds between the counter snapshots sent on the stats
                        port (0 = never)
    """

    def __init__(
        self, station_id=0, mcs=9, dest=31, depth=3, enabled=True, keep_records=True, stats_interval=1.0
    ):
        gr.basic_block.__init__(self, name="link_test", in_sig=None, out_sig=None)
        self.stats_interval = float(stats_interval)
        self._next_stats = time.monotonic() + self.stats_interval
        self.station_id = int(station_id)
        self.run = random.randrange(256)
        self.depth = max(1, int(depth))
        self.keep_records = bool(keep_records)
        self._lock = threading.Lock()
        self._mcs = int(mcs)
        self._dest = int(dest)
        self._enabled = bool(enabled)
        self._seq = 0
        self._outstanding = {}  # seq -> push time (waiting in the PHY queue)
        self._last_sent = time.monotonic()
        self.counters = {
            "pushed": 0,
            "sent": 0,
            "rejected": 0,
            "dropped": 0,  # pushed but never sent (radio switched off)
            "received": 0,
            "duplicates": 0,
            "corrupt": 0,
            "foreign": 0,  # decoded blocks that are not test blocks
            "failed": 0,
            "bits_received": 0,
        }
        self.rx_by_src = {}  # src -> blocks received
        self.fail_by_src = {}  # src -> decoder failures
        self.sent_log = []  # (seq, wall time)
        self.rx_log = {}  # src -> list of (run, seq, wall time)
        self._seen = {}  # src -> (set of recent (run, seq), deque of the same in arrival order)
        self.last_reject = ""

        for p in ("tick", "pdu", "fail", "reject"):
            self.message_port_register_in(pmt.intern(p))
        self.set_msg_handler(pmt.intern("tick"), self._on_tick)
        self.set_msg_handler(pmt.intern("pdu"), self._on_pdu)
        self.set_msg_handler(pmt.intern("fail"), self._on_fail)
        self.set_msg_handler(pmt.intern("reject"), self._on_reject)
        self.message_port_register_out(pmt.intern("tx_tb"))
        self.message_port_register_out(pmt.intern("stats"))

    # ---------------------------------------------------------------- settings
    def set_mcs(self, mcs):
        with self._lock:
            self._mcs = int(mcs)

    def set_dest(self, dest):
        with self._lock:
            self._dest = int(dest)

    def set_enabled(self, on):
        with self._lock:
            self._enabled = bool(on)

    # ---------------------------------------------------------------- transmit
    def _push(self, now):
        seq = self._seq
        self._seq += 1
        nbytes = tbs_bytes(self._mcs)
        payload = make_payload(self.station_id, self.run, seq, nbytes)
        meta = pmt.make_dict()
        meta = pmt.dict_add(meta, pmt.intern("mcs"), pmt.from_long(self._mcs))
        meta = pmt.dict_add(meta, pmt.intern("dest"), pmt.from_long(self._dest))
        meta = pmt.dict_add(meta, pmt.intern("id"), pmt.from_uint64(seq))
        self._outstanding[seq] = now
        self.counters["pushed"] += 1
        self.message_port_pub(
            pmt.intern("tx_tb"), pmt.cons(meta, pmt.init_u8vector(len(payload), list(payload)))
        )

    def _on_tick(self, msg):
        now = time.monotonic()
        with self._lock:
            if pmt.to_bool(pmt.dict_ref(msg, pmt.intern("data_sent"), pmt.PMT_F)):
                seq = int(pmt.to_uint64(pmt.dict_ref(msg, pmt.intern("id"), pmt.from_uint64(0))))
                if self._outstanding.pop(seq, None) is not None:
                    self.counters["sent"] += 1
                    self._last_sent = now
                    if self.keep_records:
                        self.sent_log.append((seq, time.time()))
            queue_len = pmt.to_long(pmt.dict_ref(msg, pmt.intern("queue_len"), pmt.from_long(0)))
            # blocks the PHY no longer holds (it was switched off): forget them
            if self._outstanding and queue_len == 0 and now - self._last_sent > 0.5:
                oldest = min(self._outstanding.values())
                if now - oldest > 0.5:
                    self.counters["dropped"] += len(self._outstanding)
                    self._outstanding.clear()
            if self._enabled:
                while len(self._outstanding) < self.depth:
                    self._push(now)
        if self.stats_interval > 0 and now >= self._next_stats:
            self._next_stats = now + self.stats_interval
            self.message_port_pub(pmt.intern("stats"), pmt.to_pmt(self.stats()))

    def _on_reject(self, msg):
        meta = pmt.car(msg) if pmt.is_pair(msg) else pmt.make_dict()
        reason = pmt.dict_ref(meta, pmt.intern("reason"), pmt.PMT_NIL)
        seq = pmt.dict_ref(meta, pmt.intern("id"), pmt.PMT_NIL)
        with self._lock:
            self.counters["rejected"] += 1
            self.last_reject = pmt.symbol_to_string(reason) if pmt.is_symbol(reason) else "?"
            if pmt.is_uint64(seq):
                self._outstanding.pop(int(pmt.to_uint64(seq)), None)
            elif pmt.is_integer(seq):
                self._outstanding.pop(int(pmt.to_long(seq)), None)

    # ---------------------------------------------------------------- receive
    def _on_pdu(self, msg):
        meta = pmt.car(msg)
        data = bytes(pmt.u8vector_elements(pmt.cdr(msg)))
        src_meta = pmt.to_long(pmt.dict_ref(meta, pmt.intern("src"), pmt.from_long(-1)))
        now = time.time()
        hdr = parse_header(data)
        with self._lock:
            self.counters["bits_received"] += 8 * len(data)
            if hdr is None:
                self.counters["foreign"] += 1
                return
            src, run, seq = hdr
            if src != src_meta or data != make_payload(src, run, seq, len(data)):
                self.counters["corrupt"] += 1
                return
            seen, order = self._seen.setdefault(src, (set(), collections.deque()))
            if (run, seq) in seen:
                self.counters["duplicates"] += 1
                return
            seen.add((run, seq))
            order.append((run, seq))
            if len(order) > SEEN_KEEP:
                seen.discard(order.popleft())
            self.counters["received"] += 1
            self.rx_by_src[src] = self.rx_by_src.get(src, 0) + 1
            if self.keep_records:
                self.rx_log.setdefault(src, []).append((run, seq, now))

    def _on_fail(self, msg):
        src = pmt.to_long(pmt.dict_ref(msg, pmt.intern("src"), pmt.from_long(-1)))
        with self._lock:
            self.counters["failed"] += 1
            self.fail_by_src[src] = self.fail_by_src.get(src, 0) + 1

    # ---------------------------------------------------------------- reports
    def stats(self):
        """A snapshot of the counters (safe to call from any thread)."""
        with self._lock:
            return {
                "station": self.station_id,
                "run": self.run,
                "mcs": self._mcs,
                "tb_bytes": tbs_bytes(self._mcs),
                "counters": dict(self.counters),
                "rx_by_src": dict(self.rx_by_src),
                "fail_by_src": dict(self.fail_by_src),
                "outstanding": len(self._outstanding),
                "last_reject": self.last_reject,
            }

    def records(self):
        """Sequence numbers and wall times of every block sent and received."""
        with self._lock:
            return {
                "run": self.run,
                "sent": list(self.sent_log),
                "received": {str(k): list(v) for k, v in self.rx_log.items()},
            }
