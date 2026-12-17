#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""The OFDMA mesh MAC, in plain Python (no GNU Radio needed to test it).

Every station sends one transport block (TB) per 10 ms frame in its own
sub-band. The MAC decides what goes into it and makes it reliable:

* Link adaptation. Each receiver measures every sender's SINR, corrects it with
  outer-loop link adaptation (OLLA: +0.05 dB for each good TB sent near the
  recommended MCS, -0.45 dB for each failed TB, which settles at about 10%
  block errors) and tells the sender which MCS to use (CQI). A TB uses an MCS
  that every station it is meant for can decode.
* Reliable traffic (chat, files): selective-repeat ARQ between each sender and
  receiver, 12-bit sequence numbers per SDU, window 512, and byte-range
  re-segmentation, so an SDU first sent in big pieces at a high MCS is resent
  in smaller ones when the MCS drops. A multicast SDU goes over the air once
  and carries one sequence number per destination.
* Unreliable traffic (voice, game state): no retransmission, a lifetime in the
  queue, segmentation and reassembly.
* Peers come and go with the control words heard; a restarted peer is noticed
  from the epoch in every TB header.
* Scheduling, most urgent first: overdue control, unreliable SDUs, resends,
  short reliable SDUs (up to 2 kB, such as chat messages), long ones (files),
  then the rest of the control. A message therefore never waits behind a file
  transfer; a long SDU still gets a TB when none went out for 1 s. Delivery is
  out of order, so the app orders messages itself.
* Half-duplex fallback: the MAC asks for half duplex when that gives its weakest
  link more bytes per frame than full duplex, and retries full duplex now and
  then.

Times are seconds of the station's own air clock, passed in by the caller.

TB layout (big endian):
    header     2 bytes: version (4 bits) | epoch (12 bits)
    sub-PDUs   until the end, or until a PAD (0x00) byte:
      CQI      0x01 n, n x [peer << 5 | mcs, sinr in 0.5 dB (int8)]
      STATUS   0x02 peer, epoch(2), n_nack << 12 | ack_sn (2),
               n_nack x [so_flag << 15 | sn (2), so_start(2) so_end(2) if so_flag]
      DATA     0x03 flags = si << 6 | am << 5 | poll << 4 | port, dests,
               am: rx_epoch << 12 | sn (3) per destination in increasing order,
               um: sn(1), so(2) if si is "last" or "middle", length(2), payload
      WINDOW   0x04 peer, rx_epoch(2), low_sn(2): the sender will not send SNs below low_sn

    rx_epoch = the receiving station's epoch as the sender knows it, so a station
    that restarted ignores reliable data and WINDOWs meant for its old self.
    The poll bit asks the receiver for a STATUS.
"""

import collections
import random
import struct

VERSION = 1
MAX_STATIONS = 5
BROADCAST = (1 << MAX_STATIONS) - 1
MCS_COUNT = 28
SN_MOD = 4096
AM_WINDOW = 512
UM_SN_MOD = 256
SO_END = 0xFFFF
MAX_NACKS = 15
MAX_SDU = 0xFFFE

PAD, CQI, STATUS, DATA, WINDOW = range(5)
CONTROL = ("cqi", "status", "window")
SI_FULL, SI_FIRST, SI_LAST, SI_MIDDLE = range(4)
HDR_LEN = 2

# 10% block error SINR (dB) of each MCS at 996 data REs, AWGN (measured with qa_codec)
MCS_THRESH_DB = (
    -5.0, -3.25, -1.0, 0.75, 2.5, 4.5, 5.5, 6.25, 7.25, 8.25, 9.0, 10.0, 11.0, 12.0,
    12.75, 13.5, 14.75, 15.5, 16.25, 17.75, 18.25, 19.0, 20.25, 21.0, 22.0, 23.25, 24.25, 24.75,
)
# TB payload bytes of each MCS: nr_tbs_mcs(996, mcs) // 8
TBS_BYTES = (
    30, 46, 76, 111, 149, 185, 217, 241, 269, 301, 325, 341, 388, 421,
    453, 480, 528, 560, 592, 640, 656, 688, 736, 768, 816, 864, 896, 912,
)

_H = struct.Struct(">H")
_HH = struct.Struct(">HH")


def sn_add(a, n):
    return (a + n) % SN_MOD


def sn_diff(a, b):
    """How far SN a is after SN b (0..4095)."""
    return (a - b) % SN_MOD


def mcs_for_sinr(sinr_db):
    """Highest MCS whose 10% BLER point is at or below sinr_db (0 if none)."""
    m = 0
    for i, t in enumerate(MCS_THRESH_DB):
        if t <= sinr_db:
            m = i
    return m


def mask_of(ids):
    m = 0
    for i in ids:
        m |= 1 << i
    return m


def ids_of(mask):
    return [i for i in range(MAX_STATIONS) if (mask >> i) & 1]


def add_range(ranges, start, end):
    """Merge [start, end) into a sorted list of disjoint ranges (returns a new list)."""
    if end <= start:
        return ranges
    out = []
    for a, b in sorted(ranges + [(start, end)]):
        if out and a <= out[-1][1]:
            if b > out[-1][1]:
                out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


class QueueFull(Exception):
    """send() was refused: too much data already waiting for that destination."""


class MacConfig:
    """MAC settings (times in seconds)."""

    def __init__(self, **kw):
        self.olla_up = 0.05  # dB per good TB near the recommended MCS
        self.olla_down = 0.45  # dB per failed TB (up/down = 1/9 -> 10% BLER)
        self.olla_min = -12.0
        self.olla_max = 6.0
        self.olla_near = 1  # a good TB counts when at most this many MCS below the recommendation
        self.sinr_alpha = 0.1  # SINR averaging per control word heard
        self.cqi_interval = 0.5  # repeat the recommended MCS at least this often
        self.cqi_valid = 3.0  # a peer's recommendation is trusted this long
        self.reciprocity_margin = 3.0  # dB below our own measurement when no CQI yet
        self.reciprocity_max_mcs = 12
        self.default_mcs = 4  # towards a peer we have never heard
        self.max_mcs = MCS_COUNT - 1
        self.status_delay = 0.03  # a STATUS waits this long for a TB its peer can decode
        self.status_repeat = 0.1  # repeat a STATUS while something is missing
        self.tail_timeout = 0.08  # missing tail of the newest SDU is reported after this
        self.cqi_delay = 0.1  # a due CQI waits this long for a TB its peer can decode
        self.poll_timeout = 0.3  # ask for a STATUS when unacknowledged data waits this long
        self.retx_guard = 0.1  # ignore NACKs for an SN resent (or its tail sent) less than this ago
        self.window_repeat = 0.1  # repeat a WINDOW until the receiver follows
        self.max_retx = 24  # give an SDU up for a destination when one hole was resent this often
        self.peer_timeout = 1.0  # a peer is down after this long without a control word
        self.peer_give_up = 10.0  # reliable data for a peer down (or deaf to us) this long fails
        self.um_lifetime = 0.5  # default lifetime of unreliable SDUs in the queue
        # real-time data (voice, game state): unreliable SDUs that live at most
        # rt_lifetime. A lost TB cannot be made good in time, so a TB led by such data
        # goes rt_mcs_backoff MCS below the recommendation (about 1.5 dB: block errors
        # around 1% instead of the 10% link adaptation aims at)
        self.rt_lifetime = 0.25
        self.rt_mcs_backoff = 2
        self.um_reassembly = 0.3  # incomplete unreliable SDUs are dropped after this
        self.max_queue_bytes = 8 << 20  # reliable bytes waiting per destination
        self.min_segment = 8  # do not cut segments shorter than this
        # scheduling: short SDUs (chat messages) go before long ones (files), so a
        # message never waits behind a file transfer; a long SDU still gets a TB
        # when nothing long went out for bulk_starve seconds
        self.short_sdu = 2048
        self.bulk_starve = 1.0
        self.hd_auto = True  # ask for half duplex on its own
        self.hd_margin = 1.25  # half duplex must promise this much more for the weakest link...
        self.hd_enter_time = 2.0  # ... for this long before we ask for it
        self.hd_memory = 300.0  # a half-duplex measurement is trusted this long
        self.hd_settle = 1.5  # time to measure after a duplex change
        self.hd_retry = 10.0  # try full duplex again after this long...
        self.hd_retry_max = 120.0  # ... doubling after each failed try, up to this
        self.hd_trial = 3.0  # length of a full-duplex trial
        self.hd_trial_settle = 0.7  # a trial measures full duplex after this (100 words/s)
        for k, v in kw.items():
            if not hasattr(self, k):
                raise TypeError("unknown MAC setting %r" % k)
            setattr(self, k, v)


class Sdu:
    """One SDU from the app, shared by all its destinations."""

    __slots__ = ("id", "data", "port", "am", "dests", "pending", "sn", "next_so", "created",
                 "expires", "um_sn", "retx_time", "failed", "bulk", "new_time")

    def __init__(self, sid, data, port, am, dests, now, expires):
        self.id = sid
        self.data = data
        self.port = port
        self.am = am
        self.dests = set(dests)  # destinations it was sent to
        self.pending = set(dests)  # destinations that have not confirmed it
        self.sn = {}  # destination -> SN (reliable)
        self.next_so = 0  # bytes sent at least once
        self.created = now
        self.expires = expires
        self.um_sn = 0
        self.retx_time = {}  # destination -> last resend time
        self.failed = False  # given up for at least one destination
        self.bulk = False  # long SDU: scheduled after the short ones
        self.new_time = -1e9  # when a piece of it last went out for the first time


class AmTx:
    """Reliable sender state towards one destination."""

    def __init__(self):
        self.next_sn = 0
        self.low_sn = 0  # lowest SN not yet confirmed or given up
        self.sdus = {}  # SN -> Sdu still waiting for confirmation
        self.retx = collections.deque()  # (sn, so_start, so_end, poll)
        self.retx_count = {}  # SN -> {start of a hole: times it was NACKed and resent}
        self.queued_bytes = 0
        self.last_tx = -1e9
        self.last_status = -1e9
        self.poll_sent = -1e9
        self.window_needed = False
        self.window_sent = -1e9

    def in_flight(self):
        return sn_diff(self.next_sn, self.low_sn)

    def advance(self):
        while self.low_sn != self.next_sn and self.low_sn not in self.sdus:
            self.low_sn = sn_add(self.low_sn, 1)


class RxBuf:
    """Reassembly of one SDU."""

    __slots__ = ("ranges", "buf", "total", "port", "last_rx", "created")

    def __init__(self, port, now):
        self.ranges = []
        self.buf = bytearray()
        self.total = None
        self.port = port
        self.last_rx = now
        self.created = now

    def add(self, so, data, last, now):
        end = so + len(data)
        if len(self.buf) < end:
            self.buf.extend(bytes(end - len(self.buf)))
        self.buf[so:end] = data
        self.ranges = add_range(self.ranges, so, end)
        if last:
            self.total = end
        self.last_rx = now

    def complete(self):
        return self.total is not None and self.ranges == [(0, self.total)]

    def payload(self):
        return bytes(self.buf[: self.total])

    def gaps(self, with_tail):
        """Missing byte ranges; the unknown tail only when with_tail."""
        out = []
        pos = 0
        for a, b in self.ranges:
            if a > pos:
                out.append((pos, a))
            pos = b
        if self.total is not None:
            if pos < self.total:
                out.append((pos, self.total))
        elif with_tail:
            out.append((pos, SO_END))
        return out


class AmRx:
    """Reliable receiver state for one sender."""

    def __init__(self):
        self.next = 0  # lowest SN not delivered
        self.highest = 0  # one past the highest SN seen
        self.bufs = {}
        self.done = set()  # delivered SNs above next
        self.status_due = None  # time the STATUS became due
        self.status_urgent = False
        self.last_status = -1e9

    def pos(self, sn):
        return sn_diff(sn, self.next)

    def advance(self):
        while self.next in self.done:
            self.done.discard(self.next)
            self.next = sn_add(self.next, 1)
        if self.pos(self.highest) > AM_WINDOW:
            self.highest = self.next

    def missing(self):
        """True when some SN below highest is not complete yet."""
        return self.next != self.highest


class Peer:
    def __init__(self, pid):
        self.id = pid
        self.epoch = None
        self.last_heard = -1e9
        self.last_feedback = -1e9  # last CQI about us or STATUS from it
        self.up = False
        self.down_since = None
        self.sinr = None  # our average SINR of its sub-band
        self.olla = 0.0
        self.cqi_value = None  # last recommendation we sent it
        self.cqi_time = -1e9
        self.cqi_due = None
        self.mcs_to = None  # what it recommends we use towards it
        self.mcs_to_time = -1e9
        self.their_sinr = None  # its SINR of our sub-band
        self.tb_ok = 0
        self.tb_fail = 0
        self.rx_bytes = 0  # bytes of good TBs from it
        self.tx_bytes = 0  # bytes of our TBs it could decode (sent at an MCS it can take)


class MacCore:
    """The MAC of one station (see the module documentation)."""

    def __init__(self, station_id, config=None, epoch=None, seed=None, log=None):
        if not 0 <= station_id < MAX_STATIONS:
            raise ValueError("station_id must be 0..4")
        self.me = station_id
        self.cfg = config or MacConfig()
        self.rng = random.Random(seed)
        self.epoch = (self.rng.randrange(1, 4096) if epoch is None else int(epoch)) & 0xFFF
        self.log = log or (lambda s: None)
        self.peers = [Peer(i) for i in range(MAX_STATIONS)]
        self.tx = [AmTx() for _ in range(MAX_STATIONS)]
        self.rx = [AmRx() for _ in range(MAX_STATIONS)]
        self.new_q = collections.deque()  # short reliable SDUs not completely sent once
        self.bulk_q = collections.deque()  # long ones (see MacConfig.short_sdu)
        self.bulk_last = 0.0  # when the bulk queue was last served or empty
        self.um_q = collections.deque()  # unreliable SDUs
        self.um_sn = 0
        self.um_rx = {}  # (src, sn) -> RxBuf
        self.next_id = 1
        self.last_send_dests = []  # destinations of the last send() call
        self._events = []
        self.now = 0.0
        self.network_hd = False
        self.hd_request = False
        self.hd_mode = "auto"  # auto, on, off
        self._hd_state = "fd"
        self._hd_since = 0.0
        self._hd_better_since = None
        self._hd_fd_rate = 0.0  # weakest link in full duplex when we asked (bytes/frame)
        self._hd_mem = None  # (time, weakest link in half duplex, active stations)
        self._hd_cooldown = -1e9
        self._hd_checked = False
        self._hd_changed = -1e9
        self._hd_wait = None  # current time between full-duplex tries
        # tell the PHY our duplex wish from the start (it may still hold an old one)
        self._phy_req = {"half_duplex": False}
        self.counters = collections.Counter()

    # ------------------------------------------------------------------ app side
    def send(self, dests, data, port=0, reliable=True, lifetime=None, now=None):
        """Queue an SDU for one or more stations and return its id.

        dests: a station id, a list of ids, or "all" (every station that is up
        for reliable SDUs, every station for unreliable ones).
        reliable: True = ARQ until every destination has it (or gives up),
        False = sent once, dropped after lifetime seconds in the queue.
        port: 0..15, passed to the receiving app.
        """
        if now is not None:
            self.now = max(self.now, now)
        data = bytes(data)
        if len(data) > MAX_SDU:
            raise ValueError("SDU longer than %d bytes" % MAX_SDU)
        if not 0 <= port < 16:
            raise ValueError("port must be 0..15")
        if dests == "all":
            ids = [p.id for p in self.peers if p.up and p.id != self.me] if reliable else [
                i for i in range(MAX_STATIONS) if i != self.me]
        elif isinstance(dests, int):
            ids = [dests]
        else:
            ids = list(dests)
        ids = sorted(set(i for i in ids if 0 <= i < MAX_STATIONS and i != self.me))
        self.last_send_dests = ids
        sid = self.next_id
        self.next_id += 1
        if not ids:
            self._events.append(("failed", sid, -1, "no destination"))
            return sid
        if reliable:
            for d in ids:
                if self.tx[d].queued_bytes + len(data) > self.cfg.max_queue_bytes:
                    raise QueueFull("queue towards station %d is full" % d)
            s = Sdu(sid, data, port, True, ids, self.now, None)
            for d in ids:
                self.tx[d].queued_bytes += len(data)
            if len(data) > self.cfg.short_sdu:
                s.bulk = True
                if not self.bulk_q:
                    self.bulk_last = self.now
                self.bulk_q.append(s)
            else:
                self.new_q.append(s)
        else:
            life = self.cfg.um_lifetime if lifetime is None else lifetime
            s = Sdu(sid, data, port, False, ids, self.now, self.now + life)
            s.um_sn = self.um_sn
            self.um_sn = (self.um_sn + 1) % UM_SN_MOD
            self.um_q.append(s)
        self.counters["sdu_queued"] += 1
        return sid

    def events(self):
        """Take the events since the last call: ("rx", src, port, data, reliable),
        ("acked", id, dest), ("done", id) (every destination acked; not sent
        when any failed), ("sent", id)
        (an unreliable SDU went out completely), ("failed", id, dest, reason)
        (dest -1: the whole SDU), ("peer_up", p), ("peer_down", p), ("peer_restart", p),
        ("duplex", "half"/"full").

        A reliable SDU is finished when every destination of send() (see
        last_send_dests) has an "acked" or a "failed" event."""
        ev, self._events = self._events, []
        return ev

    def set_half_duplex_mode(self, mode):
        """auto (the MAC decides), on (always ask) or off (never ask)."""
        if mode not in ("auto", "on", "off"):
            raise ValueError(mode)
        self.hd_mode = mode
        self._set_hd_request(mode == "on")
        self._hd_state = "fd" if mode != "on" else "forced"

    def phy_requests(self):
        """PHY control changes to apply (dict), or {}."""
        r, self._phy_req = self._phy_req, {}
        return r

    def queued_bytes(self, dest=None):
        if dest is None:
            return sum(t.queued_bytes for t in self.tx)
        return self.tx[dest].queued_bytes

    # ------------------------------------------------------------------ PHY side
    def on_ctrl(self, now, src, mcs, dest_mask, sinr_db, half_duplex=None, coord=None):
        """A control word from src was heard (once per frame per station)."""
        self.now = max(self.now, now)
        if src == self.me or not 0 <= src < MAX_STATIONS:
            return
        p = self.peers[src]
        p.last_heard = self.now
        if not p.up:
            p.up = True
            p.down_since = None
            p.last_feedback = self.now
            self._events.append(("peer_up", src))
            self.log("station %d is up" % src)
        if sinr_db is not None:
            a = self.cfg.sinr_alpha
            p.sinr = sinr_db if p.sinr is None else (1 - a) * p.sinr + a * sinr_db
        if coord is not None and coord == src and half_duplex is not None:
            self._set_network_hd(bool(half_duplex))

    def on_phy_status(self, now, half_duplex=None):
        self.now = max(self.now, now)
        if half_duplex is not None:
            self._set_network_hd(bool(half_duplex))

    def on_tb_fail(self, now, src, mcs):
        self.now = max(self.now, now)
        if not 0 <= src < MAX_STATIONS:
            return
        p = self.peers[src]
        p.tb_fail += 1
        p.olla = max(self.cfg.olla_min, p.olla - self.cfg.olla_down)
        self.counters["rx_tb_fail"] += 1

    def on_tb(self, now, src, mcs, data):
        """A TB from src was decoded (CRC good)."""
        self.now = max(self.now, now)
        if not 0 <= src < MAX_STATIONS or src == self.me:
            return
        p = self.peers[src]
        p.tb_ok += 1
        p.rx_bytes += len(data)
        rec = p.cqi_value
        if rec is not None and mcs >= rec - self.cfg.olla_near:
            p.olla = min(self.cfg.olla_max, p.olla + self.cfg.olla_up)
        self.counters["rx_tb"] += 1
        parsed = parse_tb(data)
        if parsed is None:
            self.counters["rx_tb_bad"] += 1
            return
        epoch, subs = parsed
        if p.epoch != epoch:
            if p.epoch is not None:
                self._peer_restarted(src)
            p.epoch = epoch
        for sp in subs:
            t = sp[0]
            if t == CQI:
                for peer, m, sinr in sp[1]:
                    if peer == self.me:
                        p.mcs_to = min(m, self.cfg.max_mcs)
                        p.mcs_to_time = self.now
                        p.their_sinr = sinr
                        p.last_feedback = self.now
            elif t == STATUS:
                _, peer, ep, ack_sn, nacks = sp
                if peer == self.me and ep == self.epoch:
                    p.last_feedback = self.now
                    self._on_status(src, ack_sn, nacks)
            elif t == DATA:
                _, si, am, poll, port, dests, sns, so, payload = sp
                if not (dests >> self.me) & 1:
                    continue
                if am:
                    w = sns[ids_of(dests).index(self.me)]
                    if w >> 12 != self.epoch:
                        self.counters["rx_stale"] += 1  # meant for this station before a restart
                        continue
                    self._on_am_data(src, w & 0xFFF, si, so, payload, port, poll)
                else:
                    self._on_um_data(src, sns, si, so, payload, port)
            elif t == WINDOW:
                _, peer, ep, low = sp
                if peer == self.me and ep == self.epoch:
                    self._on_window(src, low)

    # ------------------------------------------------------------------ timers
    def run_timers(self, now):
        self.now = max(self.now, now)
        now = self.now
        cfg = self.cfg
        for p in self.peers:
            if p.id == self.me:
                continue
            if p.up and now - p.last_heard > cfg.peer_timeout:
                p.up = False
                p.down_since = now
                self._events.append(("peer_down", p.id))
                self.log("station %d is down" % p.id)
            if not p.up and p.down_since is not None and now - p.down_since > cfg.peer_give_up:
                self._give_up_peer(p.id, "station down")
                p.down_since = None
            # we hear it, but it does not hear us (no CQI about us, no STATUS)
            if p.up and now - p.last_feedback > cfg.peer_give_up:
                p.last_feedback = now
                if self.tx[p.id].sdus or any(p.id in x.pending for x in self._new_sdus()):
                    self.log("station %d does not hear us" % p.id)
                    self._give_up_peer(p.id, "station does not hear us")
        # unreliable SDUs past their lifetime
        while self.um_q and self.um_q[0].expires < now:
            s = self.um_q.popleft()
            self.counters["um_expired"] += 1
            self._events.append(("failed", s.id, -1, "expired"))
        for key in [k for k, b in self.um_rx.items() if now - b.created > cfg.um_reassembly]:
            del self.um_rx[key]
            self.counters["um_rx_dropped"] += 1
        # receivers: periodic STATUS while something is missing
        for src in range(MAX_STATIONS):
            r = self.rx[src]
            if r.status_due is None and r.missing() and now - r.last_status > cfg.status_repeat:
                r.status_due = now
        # senders: when nothing was confirmed for a while, resend the last byte of
        # the newest SDU with the poll bit: the receiver then knows every SN that
        # exists and reports all it misses (it may have missed the newest ones)
        for d in range(MAX_STATIONS):
            t = self.tx[d]
            self._clean_retx(t)
            if t.in_flight() and not t.retx and self.ready(d):
                quiet = now - max(t.last_status, t.poll_sent, t.last_tx)
                if quiet > cfg.poll_timeout:
                    hi = max(t.sdus, key=lambda sn: sn_diff(sn, t.low_sn), default=None)
                    if hi is not None:
                        sd = t.sdus[hi]
                        end = min(sd.next_so, len(sd.data))
                        t.retx.append((hi, max(0, end - 1), end, True))
                        t.poll_sent = now
                        self.counters["polls"] += 1
        # CQI towards every peer we hear
        for p in self.peers:
            if p.id == self.me or not p.up or p.sinr is None:
                continue
            rec = self.recommended_mcs(p.id)
            if p.cqi_due is None and (p.cqi_value != rec or now - p.cqi_time > cfg.cqi_interval):
                p.cqi_due = now
        self._half_duplex_logic(now)

    def ready(self, p):
        """A peer can get reliable data once we know its epoch (from any TB of it)."""
        peer = self.peers[p]
        return peer.up and peer.epoch is not None

    def _rx_epoch(self, p):
        return self.peers[p].epoch or 0

    # ------------------------------------------------------------------ link adaptation
    def recommended_mcs(self, src):
        p = self.peers[src]
        if p.sinr is None:
            return None
        return min(self.cfg.max_mcs, mcs_for_sinr(p.sinr + p.olla))

    def mcs_to(self, dest):
        """MCS we use towards dest."""
        p = self.peers[dest]
        if p.mcs_to is not None and self.now - p.mcs_to_time < self.cfg.cqi_valid:
            return p.mcs_to
        if p.sinr is not None:
            m = mcs_for_sinr(p.sinr - self.cfg.reciprocity_margin)
            return max(0, min(m, self.cfg.reciprocity_max_mcs))
        return self.cfg.default_mcs

    # ------------------------------------------------------------------ building a TB
    def build_tb(self, now):
        """Next TB to send: (mcs, dest_mask, payload bytes), or None (nothing to send)."""
        self.run_timers(now)
        now = self.now
        up = [p.id for p in self.peers if p.up and p.id != self.me]
        items = self._items(now, up)
        if not items:
            return None
        # The oldest, most important data sets the MCS (every station it is meant for
        # can decode it); overdue control only caps it. Without data, control sets it.
        caps = [it[1] for it in items if it[0] in CONTROL and it[5]]
        data = [it for it in items if it[0] not in CONTROL]
        if data:
            mcs = min([data[0][1]] + caps)
            first = data[0]
            if first[0] == "um" and first[4].expires - first[4].created <= self.cfg.rt_lifetime:
                mcs = max(0, mcs - self.cfg.rt_mcs_backoff)
                self.counters["tb_rt"] += 1
        else:
            mcs = min(it[1] for it in items)
        # light traffic: the most robust MCS that still carries everything it could
        able = [p for p in up if self.mcs_to(p) >= mcs]
        need = HDR_LEN + 2 + 2 * len(able)
        for it in items:
            if set(it[2]) <= set(able):
                need += it[3]
        for m in range(0, mcs):
            if TBS_BYTES[m] >= need:
                mcs = m
                break
        able = [p for p in up if self.mcs_to(p) >= mcs]
        size = TBS_BYTES[mcs]
        out = bytearray(_H.pack((VERSION << 12) | self.epoch))
        ableset = set(able)
        cqi_done = False
        for it in items:
            if not set(it[2]) <= ableset:
                continue
            room = size - len(out)
            if room < 3:
                break
            kind = it[0]
            if kind in ("cqi", "status", "window") and not cqi_done:
                cqi_done = True
                self._emit_cqi(out, size, able, now)
                room = size - len(out)
            if kind == "status":
                self._emit_status(out, size, it[4], now)
            elif kind == "window":
                d = it[4]
                if room >= 6:
                    out += bytes([WINDOW, d]) + _HH.pack(self._rx_epoch(d), self.tx[d].low_sn)
                    self.tx[d].window_sent = now
            elif kind == "um":
                self._emit_um(out, size, it[4], ableset)
            elif kind == "retx":
                self._emit_retx(out, size, it[4], now)
            elif kind == "new":
                self._emit_new(out, size, it[4], now, ableset)
        if not cqi_done and size - len(out) >= 4:
            self._emit_cqi(out, size, able, now)
        if len(out) <= HDR_LEN:
            return None
        used = len(out)
        if used < size:
            out += bytes(size - used)
        self.counters["tb_sent"] += 1
        self.counters["tb_bytes"] += size
        for d in able:
            self.peers[d].tx_bytes += used
        self.counters["tb_used"] += used
        return mcs, mask_of(able), bytes(out)

    def _items(self, now, up):
        """What could go in the next TB, most important first:
        (kind, mcs it needs, destinations, size estimate, detail, overdue)."""
        cfg = self.cfg
        upset = set(up)
        urgent, normal, late = [], [], []

        def need(dests, reliable):
            ds = [d for d in dests if d in upset and (not reliable or self.ready(d))]
            if not ds:
                return None, ds
            return min(self.mcs_to(d) for d in ds), ds

        for src in range(MAX_STATIONS):
            r = self.rx[src]
            if r.status_due is None or not self.peers[src].up:
                continue
            m = self.mcs_to(src)
            size = self._status_report(src, now, 1 << 20)[2]
            if r.status_urgent or now - r.status_due >= cfg.status_delay:
                urgent.append(("status", m, [src], size, src, True))
            else:
                late.append(("status", m, [src], size, src, False))
        for d in range(MAX_STATIONS):
            t = self.tx[d]
            if t.window_needed and self.ready(d) and now - t.window_sent > cfg.window_repeat:
                urgent.append(("window", self.mcs_to(d), [d], 6, d, True))
        for p in self.peers:
            if p.cqi_due is not None and p.up:
                overdue = now - p.cqi_due >= cfg.cqi_delay
                it = ("cqi", self.mcs_to(p.id), [p.id], 4, p.id, overdue)
                (urgent if overdue else late).append(it)
        for s in self.um_q:
            m, ds = need(s.dests, False)
            if m is not None:
                normal.append(("um", m, ds, 8 + len(s.data) - s.next_so, s, False))
        for d in range(MAX_STATIONS):
            t = self.tx[d]
            self._clean_retx(t)
            if not t.retx or not self.ready(d):
                continue
            sn, a, b = t.retx[0][:3]
            s = t.sdus[sn]
            end = min(len(s.data), s.next_so) if b == SO_END else min(b, s.next_so)
            normal.append(("retx", self.mcs_to(d), [d], 10 + max(0, end - a), d, False))
        if not self.bulk_q:
            self.bulk_last = now
        # short SDUs first, unless the long ones have waited too long
        queues = (self.new_q, self.bulk_q)
        if now - self.bulk_last > cfg.bulk_starve:
            queues = (self.bulk_q, self.new_q)
        for q in queues:
            scanned = 0
            for s in q:
                if scanned >= 16:
                    break
                scanned += 1
                if not s.sn:
                    if not self._windows_open(s):
                        continue
                    # wait (up to 1 s) for destinations that are up but not ready yet
                    if now - s.created < 1.0 and any(
                            self.peers[d].up and not self.ready(d) for d in s.pending):
                        continue
                m, ds = need(s.pending, True)
                if m is not None:
                    normal.append(("new", m, ds, 7 + 3 * len(s.pending) + len(s.data) - s.next_so,
                                   s, False))
        return urgent + normal + late

    @staticmethod
    def _clean_retx(t):
        """Drop resend entries for SDUs that were confirmed or given up meanwhile."""
        while t.retx:
            sn, a, b = t.retx[0][:3]
            s = t.sdus.get(sn)
            if s is None:
                t.retx.popleft()
                continue
            total = len(s.data)
            end = min(total if b == SO_END else b, s.next_so)
            if a >= end and total > 0:
                t.retx.popleft()
                continue
            break

    def _windows_open(self, s):
        return all(self.tx[d].in_flight() < AM_WINDOW - 1 for d in s.pending)

    def _emit_cqi(self, out, size, able, now):
        ents = []
        for pid in able:
            p = self.peers[pid]
            rec = self.recommended_mcs(pid)
            if rec is None:
                continue
            q = int(round(max(-64.0, min(63.5, p.sinr + p.olla)) * 2))
            ents.append((pid, rec, q))
        room = size - len(out) - 2
        ents = ents[: max(0, room // 2)]
        if not ents:
            return
        out += bytes([CQI, len(ents)])
        for pid, rec, q in ents:
            out += bytes([(pid << 5) | rec, q & 0xFF])
            p = self.peers[pid]
            p.cqi_value = rec
            p.cqi_time = now
            p.cqi_due = None

    def _status_report(self, src, now, room):
        """STATUS for src that fits in room bytes: (ack_sn, nacks, size in bytes).

        Everything below ack_sn that is not in nacks has arrived. When the holes do
        not all fit, the report stops at the SDU it could not finish (ack_sn = that
        SDU, with the holes that fit): the rest goes in the next report.
        """
        r = self.rx[src]
        budget = room - 6
        nacks = []
        size = 6
        ack = r.highest
        newest = sn_add(r.highest, -1) if r.highest != r.next else None
        sn = r.next
        while sn != r.highest:
            if sn in r.done:
                sn = sn_add(sn, 1)
                continue
            b = r.bufs.get(sn)
            if b is None:
                ents = [(sn, None)]
                in_progress = False
            else:
                # the newest SDU may still be on its way: its tail is not missing yet
                in_progress = (sn == newest and b.total is None
                               and now - b.last_rx <= self.cfg.tail_timeout)
                ents = [(sn, g) for g in b.gaps(not in_progress)]
            full = False
            for e in ents:
                cost = 2 if e[1] is None else 6
                if len(nacks) >= MAX_NACKS or cost > budget:
                    full = True
                    break
                nacks.append(e)
                budget -= cost
                size += cost
            if full or in_progress:
                ack = sn  # not complete: the holes that fit are reported above
                break
            sn = sn_add(sn, 1)
        return ack, nacks, size

    def _emit_status(self, out, size, src, now):
        r = self.rx[src]
        room = size - len(out)
        if room < 6:
            return
        ack, nacks, _ = self._status_report(src, now, room)
        out += bytes([STATUS, src]) + _HH.pack(self.peers[src].epoch or 0, (len(nacks) << 12) | ack)
        for sn_, g in nacks:
            if g is None:
                out += _H.pack(sn_)
            else:
                out += _H.pack(0x8000 | sn_) + _HH.pack(g[0], min(g[1], SO_END))
        r.status_due = None
        r.status_urgent = False
        r.last_status = now
        self.counters["status_sent"] += 1

    def _seg_header_len(self, am, ndest, si):
        n = 3 + (3 * ndest if am else 1) + 2
        if si in (SI_LAST, SI_MIDDLE):
            n += 2
        return n

    @staticmethod
    def _si(start, end, total):
        first = start == 0
        last = end >= total
        if first and last:
            return SI_FULL
        if first:
            return SI_FIRST
        if last:
            return SI_LAST
        return SI_MIDDLE

    def _fit(self, out, size, am, ndest, start, end, total):
        """Bytes of [start, end) that fit in the TB (0 if the piece would be too short)."""
        room = size - len(out)
        if room - self._seg_header_len(am, ndest, self._si(start, end, total)) >= end - start:
            return end - start
        n = room - self._seg_header_len(am, ndest, SI_MIDDLE)
        if n < self.cfg.min_segment:
            return 0
        return min(n, end - start)

    def _put_data(self, out, si, am, poll, port, dests, sns, so, chunk):
        out += bytes([DATA, (si << 6) | (am << 5) | (poll << 4) | port, dests])
        if am:
            for d, sn in zip(ids_of(dests), sns):
                out += ((self._rx_epoch(d) << 12) | sn).to_bytes(3, "big")
        else:
            out += bytes([sns & 0xFF])
        if si in (SI_LAST, SI_MIDDLE):
            out += _H.pack(so)
        out += _H.pack(len(chunk)) + chunk

    def _emit_um(self, out, size, s, able):
        dests = [d for d in s.dests if d in able]
        if not dests:
            return
        total = len(s.data)
        n = self._fit(out, size, False, 0, s.next_so, total, total)
        if n <= 0 and total > 0:
            return
        a, b = s.next_so, s.next_so + n
        si = self._si(a, b, total)
        self._put_data(out, si, 0, 0, s.port, mask_of(s.dests), s.um_sn, a, s.data[a:b])
        s.next_so = b
        self.counters["um_bytes"] += n
        if b >= total:
            self.um_q.remove(s)
            self.counters["um_sent"] += 1
            self._events.append(("sent", s.id))

    def _emit_retx(self, out, size, d, now):
        t = self.tx[d]
        while t.retx and size - len(out) > 12:
            sn, a, b, poll = t.retx[0]
            s = t.sdus.get(sn)
            if s is None:
                t.retx.popleft()
                continue
            total = len(s.data)
            end = min(total if b == SO_END else b, s.next_so)
            if a >= end and total > 0:
                t.retx.popleft()
                continue
            n = self._fit(out, size, True, 1, a, end, total)
            if n <= 0 and end > a:
                return
            whole = a + n >= end
            si = self._si(a, a + n, total)
            self._put_data(out, si, 1, 1 if (poll and whole) else 0, s.port, 1 << d, [sn], a,
                           s.data[a:a + n])
            self.counters["retx_bytes"] += n
            t.last_tx = now
            s.retx_time[d] = now
            if whole:
                t.retx.popleft()
            else:
                t.retx[0] = (sn, a + n, b, poll)

    def _emit_new(self, out, size, s, now, able):
        dests = sorted(s.pending)
        if not dests:
            self._drop_new(s)
            return
        if not s.sn and not self._windows_open(s):
            return
        total = len(s.data)
        n = self._fit(out, size, True, len(dests), s.next_so, total, total)
        if n <= 0 and total > 0:
            return
        if not s.sn:
            # sequence numbers are given with the first piece that goes out
            for d in dests:
                t = self.tx[d]
                s.sn[d] = t.next_sn
                t.sdus[t.next_sn] = s
                t.next_sn = sn_add(t.next_sn, 1)
        a, b = s.next_so, s.next_so + n
        si = self._si(a, b, total)
        last = b >= total
        # ask for a STATUS with the last piece when nothing else is queued for them
        poll = 1 if last and all(not self._more_for(d, s) for d in dests) else 0
        self._put_data(out, si, 1, poll, s.port, mask_of(dests), [s.sn[d] for d in dests], a,
                       s.data[a:b])
        s.next_so = b
        s.new_time = now
        self.counters["new_bytes"] += n
        if s.bulk:
            self.bulk_last = now
        for d in dests:
            self.tx[d].last_tx = now
        if last:
            self._drop_new(s)

    def _drop_new(self, s):
        try:
            (self.bulk_q if s.bulk else self.new_q).remove(s)
        except ValueError:
            pass

    def _new_sdus(self):
        """Reliable SDUs not completely sent once (a copy: callers may drop some)."""
        return list(self.new_q) + list(self.bulk_q)

    def _more_for(self, d, skip):
        for q in (self.new_q, self.bulk_q):
            for i, s in enumerate(q):
                if i >= 32:
                    return True
                if s is not skip and d in s.pending:
                    return True
        return False

    # ------------------------------------------------------------------ ARQ receive side
    def _on_am_data(self, src, sn, si, so, payload, port, poll):
        r = self.rx[src]
        now = self.now
        pos = r.pos(sn)
        if r.status_due is None:
            r.status_due = now
        if poll:
            r.status_urgent = True
        if pos >= AM_WINDOW or sn in r.done:
            self.counters["rx_dup"] += 1
            return
        b = r.bufs.get(sn)
        if b is None:
            b = r.bufs[sn] = RxBuf(port, now)
        start = so if si in (SI_LAST, SI_MIDDLE) else 0
        b.add(start, payload, si in (SI_FULL, SI_LAST), now)
        if pos >= r.pos(r.highest):
            r.highest = sn_add(sn, 1)
        if b.complete():
            del r.bufs[sn]
            r.done.add(sn)
            self._deliver(src, b.port, b.payload(), True)
            r.advance()

    def _on_window(self, src, low):
        r = self.rx[src]
        d = r.pos(low)
        if d == 0 or d > AM_WINDOW:
            return
        sn = r.next
        while sn != low:
            if sn in r.bufs:
                del r.bufs[sn]
                self.counters["rx_skipped"] += 1
            r.done.discard(sn)
            sn = sn_add(sn, 1)
        r.next = low
        if r.pos(r.highest) > AM_WINDOW:
            r.highest = low
        r.advance()
        if r.status_due is None:
            r.status_due = self.now

    def _on_um_data(self, src, sn, si, so, payload, port):
        if si == SI_FULL:
            self._deliver(src, port, bytes(payload), False)
            return
        key = (src, sn)
        b = self.um_rx.get(key)
        if b is None:
            b = self.um_rx[key] = RxBuf(port, self.now)
        start = so if si in (SI_LAST, SI_MIDDLE) else 0
        b.add(start, payload, si == SI_LAST, self.now)
        if b.complete():
            del self.um_rx[key]
            self._deliver(src, port, b.payload(), False)

    def _deliver(self, src, port, data, reliable):
        self.counters["rx_sdu"] += 1
        self.counters["rx_bytes"] += len(data)
        self._events.append(("rx", src, port, data, reliable))

    # ------------------------------------------------------------------ ARQ send side
    def _on_status(self, d, ack, nacks):
        t = self.tx[d]
        now = self.now
        t.last_status = now
        span = t.in_flight()
        if sn_diff(ack, t.low_sn) > span:
            # an old report, or the receiver is behind a WINDOW we sent
            return
        # The receiver follows our window once the first SN it misses is not below
        # low_sn. (Not ack alone: a report whose NACK list filled up with SNs we gave
        # up can end exactly at low_sn while the receiver still waits for them.)
        first = nacks[0][0] if nacks else ack
        behind = 0 < sn_diff(t.low_sn, first) <= AM_WINDOW
        if behind:
            t.window_needed = True
        elif t.window_needed:
            t.window_needed = False
        nacked = {}
        for sn, g in nacks:
            if sn_diff(sn, t.low_sn) < sn_diff(ack, t.low_sn) or sn == ack:
                nacked.setdefault(sn, []).append(g)
        sn = t.low_sn
        while sn != ack:
            if sn not in nacked:
                s = t.sdus.get(sn)
                if s is not None:
                    self._confirmed(d, sn, s)
            sn = sn_add(sn, 1)
        for sn, gaps in nacked.items():
            s = t.sdus.get(sn)
            if s is None:
                continue
            if now - s.retx_time.get(d, -1e9) < self.cfg.retx_guard:
                continue
            queued = {(e[0], e[1], e[2]) for e in t.retx if e[0] == sn}
            counts = t.retx_count.setdefault(sn, {})
            given_up = False
            for g in gaps:
                a, b = (0, SO_END) if g is None else g
                if a >= s.next_so and len(s.data) > 0:
                    continue  # not sent yet: it is still coming as new data
                if g is not None and b == SO_END and now - s.new_time < self.cfg.retx_guard:
                    continue  # the tail may still be on its way (the SDU is being sent)
                if (sn, a, b) in queued:
                    continue
                # a hole that keeps coming back means the link cannot carry it
                counts[a] = counts.get(a, 0) + 1
                if counts[a] > self.cfg.max_retx:
                    self._abandon(d, sn, "too many retransmissions")
                    given_up = True
                    break
                t.retx.append((sn, a, b, False))
            if not given_up:
                s.retx_time[d] = now
        t.advance()

    def _confirmed(self, d, sn, s):
        t = self.tx[d]
        del t.sdus[sn]
        t.retx_count.pop(sn, None)
        t.queued_bytes -= len(s.data)
        s.pending.discard(d)
        self._events.append(("acked", s.id, d))
        if not s.pending and s.next_so >= len(s.data) and not s.failed:
            self._events.append(("done", s.id))
            self.counters["sdu_done"] += 1

    def _abandon(self, d, sn, why):
        t = self.tx[d]
        s = t.sdus.pop(sn, None)
        t.retx_count.pop(sn, None)
        if s is None:
            return
        t.queued_bytes -= len(s.data)
        s.pending.discard(d)
        s.failed = True
        t.retx = collections.deque(e for e in t.retx if e[0] != sn)
        t.window_needed = True
        t.advance()
        if not s.pending and s.next_so < len(s.data):
            self._drop_new(s)
        self.counters["sdu_failed"] += 1
        self._events.append(("failed", s.id, d, why))
        self.log("gave up SDU %d for station %d: %s" % (s.id, d, why))

    def _give_up_peer(self, d, why):
        t = self.tx[d]
        for sn in list(t.sdus):
            self._abandon(d, sn, why)
        # SDUs not started yet: drop this destination
        for s in self._new_sdus():
            if d in s.pending and d not in s.sn:
                s.pending.discard(d)
                s.failed = True
                t.queued_bytes -= len(s.data)
                self._events.append(("failed", s.id, d, why))
                if not s.pending:
                    self._drop_new(s)

    def _peer_restarted(self, src):
        self.log("station %d restarted" % src)
        self._events.append(("peer_restart", src))
        self._give_up_peer(src, "station restarted")
        # a fresh start in both directions
        t = self.tx[src]
        for s in self._new_sdus():
            if src in s.pending:
                s.pending.discard(src)
                s.failed = True
                t.queued_bytes -= len(s.data)
                self._events.append(("failed", s.id, src, "station restarted"))
                if not s.pending:
                    self._drop_new(s)
        self.tx[src] = AmTx()
        self.rx[src] = AmRx()
        for key in [k for k in self.um_rx if k[0] == src]:
            del self.um_rx[key]
        p = self.peers[src]
        p.olla = 0.0
        p.mcs_to = None
        p.last_feedback = self.now

    # ------------------------------------------------------------------ half duplex
    def _set_network_hd(self, hd):
        if hd != self.network_hd:
            self.network_hd = hd
            self._events.append(("duplex", "half" if hd else "full"))
            self._hd_changed = self.now
            # every link changes with the mode: measure afresh, and use what our
            # own measurement says until the peers report again
            for p in self.peers:
                p.sinr = None
                p.olla = 0.0
                p.mcs_to_time = -1e9
                p.cqi_value = None
                p.cqi_due = None

    def _set_hd_request(self, on):
        if on != self.hd_request:
            self.hd_request = on
            self._phy_req["half_duplex"] = on
            self.log("asking for %s duplex" % ("half" if on else "full"))

    def _n_active(self):
        return 1 + sum(1 for p in self.peers if p.up and p.id != self.me)

    def _weakest_rate(self, half):
        """Bytes per frame this station gets from its weakest peer: the TB size of
        the MCS it would recommend, shared by every active station in half duplex.
        None while it has no measurement."""
        recs = [self.recommended_mcs(p.id) for p in self.peers if p.up and p.id != self.me]
        recs = [r for r in recs if r is not None]
        if not recs:
            return None
        return TBS_BYTES[min(recs)] / (self._n_active() if half else 1)

    def _hd_estimate(self, now):
        """What half duplex would give the weakest link: the last measurement when it
        is recent and the network is the same size, else the best it could give."""
        mem = self._hd_mem
        n = self._n_active()
        if mem is not None and now - mem[0] < self.cfg.hd_memory and mem[2] == n:
            return mem[1]
        return TBS_BYTES[self.cfg.max_mcs] / n

    def _half_duplex_logic(self, now):
        """Picks the duplex mode that gives this station's weakest receive link more
        bytes per frame (half duplex: better SINR, but 1/n of the frames).
        fd: half duplex looks better by hd_margin for hd_enter_time -> ask (hd).
        hd: once settled, measure; keep it only if it is better; after the retry
        time try full duplex again (trial) and go back if it is still worse."""
        cfg = self.cfg
        if self.hd_mode != "auto" or not cfg.hd_auto:
            return
        settled = now - self._hd_changed > cfg.hd_settle
        st = self._hd_state
        if st == "fd":
            if self.network_hd or not settled or now < self._hd_cooldown:
                self._hd_better_since = None
                return
            fd = self._weakest_rate(False)
            if fd is None or self._hd_estimate(now) <= cfg.hd_margin * fd:
                self._hd_better_since = None
                return
            if self._hd_better_since is None:
                self._hd_better_since = now
            elif now - self._hd_better_since >= cfg.hd_enter_time:
                self.log("weakest link gets %.0f B/frame in full duplex, half duplex may give %.0f"
                         % (fd, self._hd_estimate(now)))
                self._hd_fd_rate = fd
                self._hd_better_since = None
                self._hd_checked = False
                self._hd_since = now
                self._hd_state = "hd"
                self._set_hd_request(True)
        elif st == "hd":
            if self._n_active() < 2:
                self._set_hd_request(False)
                self._hd_state = "fd"
                return
            if not self.network_hd or not settled:
                return
            if not self._hd_checked:
                hd = self._weakest_rate(True)
                if hd is None:
                    return
                self._hd_checked = True
                self._hd_mem = (now, hd, self._hd_active_n())
                if hd <= self._hd_fd_rate:
                    self.log("half duplex gives the weakest link %.0f B/frame, full duplex %.0f: "
                             "back to full duplex" % (hd, self._hd_fd_rate))
                    self._set_hd_request(False)
                    self._hd_state = "fd"
                    self._hd_cooldown = now + self._retry_wait()
                    self._hd_wait = min(cfg.hd_retry_max, 2 * self._retry_wait())
                    return
                self.log("half duplex gives the weakest link %.0f B/frame, full duplex %.0f"
                         % (hd, self._hd_fd_rate))
            if now - self._hd_since > self._retry_wait():
                self._hd_mem = (now, self._weakest_rate(True) or 0.0, self._hd_active_n())
                self._set_hd_request(False)
                self._hd_state = "trial"
                self._hd_since = now
        elif st == "trial":
            if self._n_active() < 2:
                self._hd_state = "fd"
                return
            # full duplex hears every peer every frame: a short look is enough, and
            # on weak links every second of the trial is a second of poor service
            settled = now - self._hd_changed > cfg.hd_trial_settle
            if self.network_hd or not settled:
                if now - self._hd_since > cfg.hd_trial + 5.0:
                    self._hd_state = "fd"  # another station keeps half duplex on
                return
            fd = self._weakest_rate(False)
            if fd is None:
                return
            hd = self._hd_estimate(now)
            if hd > cfg.hd_margin * fd:
                # still worse in full duplex: back to half, and wait longer next time
                self.log("full duplex still gives the weakest link only %.0f B/frame (half %.0f)"
                         % (fd, hd))
                self._hd_wait = min(cfg.hd_retry_max, 2 * self._retry_wait())
                self._hd_fd_rate = fd
                self._hd_checked = True
                self._hd_since = now
                self._hd_state = "hd"
                self._set_hd_request(True)
            elif now - self._hd_since > cfg.hd_trial:
                self._hd_state = "fd"
                self._hd_wait = None

    def _hd_active_n(self):
        return self._n_active()

    def _retry_wait(self):
        return self._hd_wait if self._hd_wait is not None else self.cfg.hd_retry

    # ------------------------------------------------------------------ reports
    def link_table(self):
        out = []
        for p in self.peers:
            if p.id == self.me:
                continue
            out.append({
                "station": p.id,
                "up": p.up,
                "sinr_db": None if p.sinr is None else round(p.sinr, 2),
                "olla_db": round(p.olla, 2),
                "mcs_in": self.recommended_mcs(p.id),
                "mcs_out": self.mcs_to(p.id),
                "their_sinr_db": p.their_sinr,
                "tb_ok": p.tb_ok,
                "tb_fail": p.tb_fail,
                "rx_bytes": p.rx_bytes,
                "tx_bytes": p.tx_bytes,
                "queued_bytes": self.tx[p.id].queued_bytes,
                "in_flight": self.tx[p.id].in_flight(),
            })
        return out

    def stats(self):
        d = dict(self.counters)
        d["epoch"] = self.epoch
        d["half_duplex"] = self.network_hd
        d["asking_half_duplex"] = self.hd_request
        return d


def parse_tb(data):
    """Split a TB into (epoch, [sub-PDU tuples]); None when it is not a MAC TB."""
    n = len(data)
    if n < HDR_LEN:
        return None
    (h,) = _H.unpack_from(data, 0)
    if h >> 12 != VERSION:
        return None
    subs = []
    pos = HDR_LEN
    mv = memoryview(data)
    while pos < n:
        t = data[pos]
        if t == PAD:
            break
        if t == CQI:
            if pos + 2 > n:
                break
            cnt = data[pos + 1]
            end = pos + 2 + 2 * cnt
            if end > n:
                break
            ents = []
            for i in range(cnt):
                b0 = data[pos + 2 + 2 * i]
                q = data[pos + 3 + 2 * i]
                ents.append((b0 >> 5, b0 & 31, (q - 256 if q > 127 else q) / 2.0))
            subs.append((CQI, ents))
            pos = end
        elif t == STATUS:
            if pos + 6 > n:
                break
            peer = data[pos + 1]
            ep, w = _HH.unpack_from(data, pos + 2)
            cnt, ack = w >> 12, w & 0xFFF
            p = pos + 6
            nacks = []
            ok = True
            for _ in range(cnt):
                if p + 2 > n:
                    ok = False
                    break
                (e,) = _H.unpack_from(data, p)
                p += 2
                if e & 0x8000:
                    if p + 4 > n:
                        ok = False
                        break
                    a, b = _HH.unpack_from(data, p)
                    p += 4
                    nacks.append((e & 0xFFF, (a, b)))
                else:
                    nacks.append((e & 0xFFF, None))
            if not ok:
                break
            subs.append((STATUS, peer, ep, ack, nacks))
            pos = p
        elif t == DATA:
            if pos + 3 > n:
                break
            flags = data[pos + 1]
            dests = data[pos + 2] & BROADCAST
            si, am, poll, port = flags >> 6, (flags >> 5) & 1, (flags >> 4) & 1, flags & 15
            p = pos + 3
            if am:
                k = bin(dests).count("1")
                if p + 3 * k > n:
                    break
                sns = [int.from_bytes(data[p + 3 * i:p + 3 * i + 3], "big") for i in range(k)]
                p += 3 * k  # each rx_epoch << 12 | sn
            else:
                if p + 1 > n:
                    break
                sns = data[p]
                p += 1
            so = 0
            if si in (SI_LAST, SI_MIDDLE):
                if p + 2 > n:
                    break
                (so,) = _H.unpack_from(data, p)
                p += 2
            if p + 2 > n:
                break
            (ln,) = _H.unpack_from(data, p)
            p += 2
            if p + ln > n:
                break
            subs.append((DATA, si, am, poll, port, dests, sns, so, bytes(mv[p:p + ln])))
            pos = p + ln
        elif t == WINDOW:
            if pos + 6 > n:
                break
            ep, low = _HH.unpack_from(data, pos + 2)
            subs.append((WINDOW, data[pos + 1], ep, low & 0xFFF))
            pos += 6
        else:
            break
    return h & 0xFFF, subs
