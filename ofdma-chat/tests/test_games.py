"""Matches over the stand-in network: lobbies, AI seats, 5-station Ludo and arena
matches, a spectator joining mid-match, who gets the arena's snapshots, a player leaving,
the host leaving, finished matches going quiet, replays (damaged ones too), and the chat
invite card. Needs the game core library (games/core, or $OFDMA_GAMES_LIB)."""

import itertools
import os
import random
import sys
import unittest
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from harness import Sim, ALL  # noqa: E402
from ofdma_chat import wire  # noqa: E402
from ofdma_chat.games import cores  # noqa: E402

if cores.available():
    from ofdma_chat.games import protocol  # noqa: E402


def setup(n=5, seed=1, loss=float(os.environ.get("GAME_LOSS", "0"))):
    sim = Sim(n=n, seed=seed, loss=loss)
    gms = [protocol.GameManager(e) for e in sim.engines]
    sim.run(4.0)  # stations meet (presence)
    return sim, gms


def ludo_driver(gms, rng):
    """Plays every human seat like a person would, a little after its turn comes."""
    due = {}

    def drive(now):
        for gm in gms:
            for mid, c in gm.joined.items():
                if c.info.game != "ludo" or not c.ludo_my_turn():
                    continue
                key = (id(gm), c.core.s.move_no)
                if key not in due:
                    due[key] = now + rng.uniform(0.2, 0.6)
                elif now >= due[key] and due[key] > 0:
                    due[key] = -1
                    if c.core.phase == cores.LUDO_ROLL:
                        gm.ludo_roll(mid)
                    else:
                        gm.ludo_move(mid, c.core.ai(1, rng.getrandbits(64)))
    return drive


def seen(sim, gms, mid):
    """Wait until every station has heard the match announced."""
    assert sim.run_until(lambda: all(mid in g.matches for g in gms), 10)


def on_air(engine):
    """What an engine sends from now on: (destinations, kind) of every record."""
    out, send = [], engine.tr.send

    def spy(dest, data, **kw):
        dests = dest if dest == "all" else {dest} if isinstance(dest, int) else set(dest)
        out.extend((dests, r.get("g") or r.get("k")) for r in wire.decode(data))
        return send(dest, data, **kw)
    engine.tr.send = spy
    return out


def run_with(sim, fn, cond, limit):
    end = sim.clock.t + limit
    while sim.clock.t < end:
        sim.step()
        fn(sim.clock.t)
        if cond():
            return True
    return False


@unittest.skipUnless(cores.available(), "game core library not built")

def check_knockouts(tc, gms, mid, rep, spectator):
    """Knockout replays: the host's own view cuts one clip per knockout, a spectator who
    joined late cuts the ones it saw, and every frame is the host's state at that tick."""
    truth = {}
    for a in rep.arena():
        truth[a.tick] = a.hash()
    host_clips = gms[0].joined[mid].knockouts.clips
    tc.assertGreater(len(host_clips), 0)
    want = {(c.tick, c.killer, c.victim) for c in host_clips}
    clips = gms[spectator].joined[mid].knockouts.clips
    tc.assertGreater(len(clips), 0)
    for c in clips:
        tc.assertIn((c.tick, c.killer, c.victim), want)
        tc.assertTrue(c.done)
        ticks = [f.tick for f in c.frames]
        tc.assertEqual(ticks, sorted(set(ticks)))
        tc.assertLessEqual(ticks[0], c.tick)
        tc.assertGreaterEqual(ticks[-1], c.tick)
        for f in c.frames:
            tc.assertEqual(f.hash(), truth[f.tick])
            if f.tick >= c.tick:
                tc.assertFalse(f.s.v[c.victim].alive)
    print("knockouts: host cut %d clips, spectator %d (%s)" % (
        len(host_clips), len(clips), ", ".join("%d frames" % len(c.frames) for c in clips)))
    return host_clips

class TestGames(unittest.TestCase):
    def test_lobby_and_invite(self):
        sim, gms = setup(seed=6)
        try:
            mid = gms[0].host("ludo", players=4, cid=ALL)
            seen(sim, gms, mid)
            # the chat shows a game card everywhere
            self.assertTrue(sim.run_until(lambda: all(
                any((m["att"] or {}).get("game", {}).get("m") == mid
                    for m in e.store.messages(ALL)) for e in sim.engines), 10))
            gms[1].join(mid, 1)
            gms[2].join(mid, 2)
            gms[0].set_ai_seat(mid, 3)
            sim.run(1.0)
            seats = gms[4].matches[mid].seats
            self.assertEqual([s[0] for s in seats[:3]], [sim.iid(0), sim.iid(1), sim.iid(2)])
            self.assertTrue(seats[3][1])
            self.assertFalse(gms[0].hosting[mid].can_start())  # 1 and 2 not ready
            gms[1].ready(mid)
            gms[2].ready(mid)
            gms[0].set_options(mid, safe_squares=0, move_timer_s=20)
            sim.run(1.0)
            self.assertEqual(gms[3].matches[mid].opts["safe_squares"], 0)
            self.assertTrue(gms[0].start(mid))
            sim.run(1.0)
            for g in gms[:3]:
                self.assertEqual(g.joined[mid].info.state, "playing")
            self.assertEqual(gms[3].matches[mid].state, "playing")
        finally:
            sim.close()

    def test_ludo_five_stations(self):
        sim, gms = setup(seed=6)
        rng = random.Random(7)
        try:
            mid = gms[0].host("ludo", players=4)
            seen(sim, gms, mid)
            for i in (1, 2):
                gms[i].join(mid, i)
            gms[0].set_ai_seat(mid, 3)
            sim.run(1.0)
            gms[1].ready(mid)
            gms[2].ready(mid)
            sim.run(1.0)
            gms[3].watch(mid)  # watching from the lobby
            sim.run(0.5)
            self.assertTrue(gms[0].start(mid))
            drive = ludo_driver(gms, rng)
            host = gms[0].hosting[mid]
            run_with(sim, drive, lambda: host.core.s.move_no >= 60, 120)
            # station 4 comes in mid-match and must be in step within 5 s
            t0 = sim.clock.t
            gms[4].watch(mid)
            self.assertTrue(run_with(sim, drive, lambda: gms[4].joined[mid].in_sync_with(host), 5))
            synced = sim.clock.t - t0
            gms[4].say(mid, "go blue!")
            for _ in range(5):  # reactions are unreliable: a lost one is not resent
                gms[3].react(mid, "\U0001F525")
            self.assertTrue(run_with(sim, drive, lambda: host.state == "ended", 1500))
            sim.run(2.0)
            for i in range(5):
                c = gms[i].joined[mid]
                self.assertEqual(c.core.hash(), host.core.hash(), "station %d" % i)
                self.assertEqual(c.desyncs, 0)
                self.assertEqual(gms[i].matches[mid].state, "ended")
            self.assertTrue(any(x["tx"] == "go blue!" for x in gms[1].joined[mid].chat))
            self.assertTrue(gms[2].joined[mid].emojis)
            self.assertGreaterEqual(host.viewers(), 1)
            # the replay plays back to the same board
            rep = protocol.Replay(gms[0].replays[mid])
            last = None
            for g in rep.ludo():
                last = g.hash()
            self.assertEqual(last, host.core.hash())
            print("\nludo: %d moves, spectator in step after %.1f s, replay %d bytes"
                  % (host.core.s.move_no, synced, len(gms[0].replays[mid])))
        finally:
            sim.close()

    def test_ludo_player_leaves_ai_plays_on(self):
        sim, gms = setup(n=3, seed=5)
        rng = random.Random(1)
        try:
            mid = gms[0].host("ludo", players=2)
            seen(sim, gms, mid)
            gms[1].join(mid, 1)
            sim.run(0.5)
            gms[1].ready(mid)
            sim.run(0.5)
            self.assertTrue(gms[0].start(mid))
            drive = ludo_driver(gms, rng)
            host = gms[0].hosting[mid]
            run_with(sim, drive, lambda: host.core.s.move_no >= 20, 60)
            gms[1].leave(mid)
            sim.run(1.0)
            self.assertTrue(host.seats[1][1])  # AI took the seat
            self.assertTrue(run_with(sim, drive, lambda: host.state == "ended", 1500))
        finally:
            sim.close()

    def test_arena_five_stations(self):
        sim, gms = setup(seed=6)
        rng = random.Random(3)
        try:
            mid = gms[0].host("arena", players=5, time_limit_s=60, shrink_start_s=10, shrink_len_s=30)
            seen(sim, gms, mid)
            for i in (1, 2, 3):
                gms[i].join(mid, i)
            gms[0].set_ai_seat(mid, 4)
            sim.run(1.0)
            for i in (1, 2, 3):
                gms[i].ready(mid)
            sim.run(1.0)
            self.assertTrue(gms[0].start(mid))
            host = gms[0].hosting[mid]
            checked = [0]
            wrong = [0]

            def drive(now):
                # people steer at random-ish, changing their mind a few times a second
                for i in range(4):
                    c = gms[i].joined.get(mid)
                    if c is None or c.seat is None or rng.random() > 0.1:
                        continue
                    gms[i].arena_control(mid, rng.randint(40, 127), rng.randint(-127, 127),
                                         rng.random() < 0.5)
                # every decoded snapshot matches the host's state at that tick
                for g in gms[1:]:
                    c = g.joined.get(mid)
                    if c is None or c.latest is None:
                        continue
                    t = c.latest.tick
                    h = host.history.get(t)
                    if h is not None and getattr(c, "_checked", -1) != t:
                        c._checked = t
                        checked[0] += 1
                        if h.hash() != c.latest.hash():
                            wrong[0] += 1
                    c.predicted()  # the drawing path works on every station

            run_with(sim, drive, lambda: host.core.tick >= 300, 30)
            t0 = sim.clock.t
            gms[4].watch(mid)
            self.assertTrue(run_with(sim, drive, lambda: gms[4].joined[mid].in_sync_with(host), 5))
            synced = sim.clock.t - t0
            self.assertTrue(run_with(sim, drive, lambda: host.state == "ended", 90))
            sim.run(1.0)
            self.assertGreater(checked[0], 1000)
            self.assertEqual(wrong[0], 0)
            for i in range(5):
                self.assertEqual(gms[i].matches[mid].state, "ended")
                self.assertEqual(gms[i].joined[mid].desyncs, 0)
            self.assertEqual(gms[4].joined[mid].latest.hash(), host.core.hash())
            rep = protocol.Replay(gms[0].replays[mid])
            last = None
            for a in rep.arena():
                last = a.hash()
            self.assertEqual(last, host.core.hash())
            snaps = gms[0].stats["sent_snap"]
            print("\narena: %d ticks, %d snapshots checked, spectator in step after %.1f s, "
                  "replay %d bytes, result %r" % (host.core.tick, checked[0], synced,
                                                   len(gms[0].replays[mid]), host.result))
            self.assertGreater(snaps, host.core.tick * 0.9)
            check_knockouts(self, gms, mid, rep, spectator=4)
        finally:
            sim.close()

    def test_arena_snapshots_go_only_to_the_match(self):
        # the MAC sends at the speed of the weakest station addressed, so a station that is
        # not in the match must not be addressed: 0 hosts, 1 plays, 2 watches
        sim, gms = setup(seed=3)
        try:
            mid = gms[0].host("arena", players=3, countdown_s=60)  # nobody is out before the test is over
            seen(sim, gms, mid)
            sim.engines[0].station_of.clear()  # the host need not know them from their presence
            sent = on_air(sim.engines[0])

            def heard(seconds):
                del sent[:]
                sim.run(seconds)
                dests = [d for d, g in sent if g == "snap"]
                return len(dests) / seconds, set().union(*dests) if dests else set()

            gms[1].join(mid, 1)
            gms[2].watch(mid)
            gms[0].set_ai_seat(mid, 2)
            sim.run(0.5)
            gms[1].ready(mid)
            sim.run(0.5)
            self.assertTrue(gms[0].start(mid))
            rate, to = heard(3.0)
            self.assertEqual(to, {1, 2})
            self.assertGreater(rate, 28)
            for i in (3, 4):
                self.assertEqual(gms[i].stats["got_snap"], 0)
                self.assertEqual(gms[i].matches[mid].state, "playing")  # it still knows of the match
            # a spectator comes in and another one goes
            gms[3].watch(mid)
            gms[2].leave(mid)
            sim.run(0.5)
            self.assertEqual(heard(1.0)[1], {1, 3})
            self.assertTrue(gms[3].joined[mid].in_sync_with(gms[0].hosting[mid]))
            # its "here" gets lost: the acknowledgements show that it still watches
            gms[3].joined[mid].next_here = sim.clock.t + 1000
            sim.run(protocol.VIEWER_TIMEOUT + 1)
            self.assertEqual(heard(1.0)[1], {1, 3})
            # its app stops: no more snapshots for it once it has been silent for a while
            gms[3].joined.pop(mid)
            sim.run(protocol.VIEWER_TIMEOUT + 1)
            self.assertEqual(heard(1.0)[1], {1})
            # the last player goes, the computer plays on: nothing to send
            gms[1].leave(mid)
            sim.run(0.5)
            self.assertEqual(heard(1.0), (0, set()))
            c = gms[0].joined[mid]
            self.assertEqual(c.latest.hash(), gms[0].hosting[mid].core.hash())  # the host's own view goes on
        finally:
            sim.close()

    def test_finished_matches_go_quiet(self):
        sim, gms = setup(n=4, seed=8)
        try:
            mid = gms[0].host("ludo", players=2, cid=ALL)
            seen(sim, gms, mid)
            gms[0].set_ai_seat(mid, 1)
            gms[1].watch(mid)
            gms[2].watch(mid)
            sim.run(0.5)
            self.assertTrue(gms[0].start(mid))
            sim.run(5.0)
            sim.net.set_radio(3, False)  # this station misses the end
            result = {"winners": [1], "ranks": {"1": 1}}
            gms[0].hosting[mid].finish(result)
            sim.run(20.0)
            sim.net.set_radio(3, True)
            sim.run(5.0)
            for g in gms:
                self.assertEqual((g.matches[mid].state, g.matches[mid].result), ("ended", result))
            gms[0].leave(mid)
            gms[2].leave(mid)
            sim.run(protocol.ANN_ENDED)
            # from here on the match costs no air time, also while station 1 still has it open
            sent = [on_air(e) for e in sim.engines]
            sim.dt = 0.1
            sim.run(300.0)
            self.assertEqual([[g for _, g in x if g in ("ann", "here")] for x in sent], [[]] * 4)
            self.assertIn(mid, gms[2].matches)
            self.assertIn(mid, gms[0].hosting)
            gms[3].watch(mid)  # opening it late still shows the board
            sim.run(1.0)
            self.assertEqual(gms[3].joined[mid].core.hash(), gms[0].hosting[mid].core.hash())
            gms[3].leave(mid)
            sim.run(protocol.LIST_ENDED)
            for i in (0, 2, 3):  # off the lists, but a chat card can still tell that it is over
                self.assertNotIn(mid, gms[i].matches)
                self.assertIn(mid, gms[i].over)
            self.assertNotIn(mid, gms[0].hosting)
            self.assertIn(mid, gms[1].matches)
            # its replay can still be shared, and the file plays back to the same board
            key = gms[0].share_replay(ALL, mid)
            there = sim.engines[2]
            self.assertTrue(sim.run_until(lambda: there.store.message(*key) and there.blob_bytes(
                there.store.message(*key)["att"]["f"]), 30))
            att = there.store.message(*key)["att"]
            self.assertEqual((att["mi"], att["nm"]), (protocol.REPLAY_MIME, "Ludo replay.ofr"))
            boards = [g.hash() for g in protocol.Replay(there.blob_bytes(att["f"])).ludo()]
            self.assertEqual(boards[-1], gms[1].joined[mid].core.hash())
        finally:
            sim.close()

    def test_host_closes_a_lobby(self):
        sim, gms = setup(n=2, seed=9)
        try:
            for game in protocol.GAMES:
                mid = gms[0].host(game)
                seen(sim, gms, mid)
                gms[1].join(mid, 1)
                sim.run(0.5)
                gms[0].hosting[mid].finish({"why": "host left"})
                gms[0].leave(mid)
                sim.run(0.5)
                info = gms[1].matches[mid]
                self.assertEqual((info.state, info.result), ("ended", {"why": "host left"}))
                self.assertEqual(gms[0].replays, {})  # it never started: nothing to play again
        finally:
            sim.close()

    def test_damaged_replays(self):
        # a replay can come from another station: whatever is in the file, it either plays
        # or raises ValueError
        rng = random.Random(12)
        opts = {"ludo": cores.options_dict(cores.ludo_options()), "arena": cores.options_dict(cores.arena_options())}
        packed = [cores.pack_input(rng.randint(-127, 127), rng.randint(-127, 127), True) for _ in range(5 * 400)]
        flat = b"".join((p & 0xFFFFFFFF).to_bytes(4, "little") for p in packed)
        good = {"ludo": {"v": 1, "gm": "ludo", "nm": "Ludo", "seats": [[7, False, True], [None, True, True]],
                         "opt": opts["ludo"], "seed": 0, "log": [[6, -1], [0, 0], [3, -1], [0, 0]]},
                "arena": {"v": 1, "gm": "arena", "nm": "Arena", "seats": [[7, False, True], [None, True, True]],
                          "opt": opts["arena"], "seed": 5, "in": zlib.compress(flat)}}

        def play(rep, most=10 ** 6):
            data = rep if isinstance(rep, bytes) else b"OFR1" + wire.packb(rep)
            r = protocol.Replay(data)
            return sum(1 for _ in itertools.islice(getattr(r, r.game)(), most))

        self.assertEqual((play(good["ludo"]), play(good["arena"])), (5, 401))
        bomb = zlib.compress(bytes(protocol.REPLAY_INPUTS_MAX + 20), 9)
        self.assertLess(len(bomb), 40000)
        bad = [("ludo", "gm", "chess"), ("ludo", "gm", ["ludo"]), ("ludo", "seats", [[7, False, True]]),
               ("ludo", "seats", [[7, False, True]] * 5), ("ludo", "seats", [7, 8]), ("ludo", "seats", 3),
               ("ludo", "seats", [[-1, False, True]] * 2), ("ludo", "seats", [[1 << 63, False, True]] * 2),
               ("ludo", "opt", {"cheat": 1}), ("ludo", "opt", {"__class__": 1}), ("ludo", "opt", []),
               ("ludo", "log", [[7, -1]]), ("ludo", "log", [[6, -1], [0, 9]]), ("ludo", "log", [[6, -1], [6, -1]]),
               ("ludo", "log", [["x", "y"]]), ("ludo", "log", [[float("inf"), 0]]), ("ludo", "log", None),
               ("arena", "opt", {"players": 2, "rockets": 9}), ("arena", "seed", "x"), ("arena", "in", 1 << 40),
               ("arena", "in", b"junk"), ("arena", "in", good["arena"]["in"][:-9]), ("arena", "in", bomb),
               ("arena", "in", zlib.compress(flat[:-3]))]
        for game, key, value in bad:
            with self.subTest(game=game, key=key, value=repr(value)[:40]), self.assertRaises(ValueError):
                play(dict(good[game], **{key: value}))
        for data in (b"", b"OFR1", b"PK\x03\x04" + bytes(50), b"OFR1" + wire.packb([1, 2])):
            self.assertRaises(ValueError, play, data)
        # damage at random: bytes of the file, then values that still make a readable file
        played = 0
        for k in range(1200):
            game = protocol.GAMES[k % 2]
            data = dict(good[game], opt=dict(good[game]["opt"]))
            if k < 400:
                data = bytearray(b"OFR1" + wire.packb(data))
                for _ in range(rng.randint(1, 4)):
                    data[rng.randrange(len(data))] = rng.randrange(256)
                data = bytes(data)
            else:
                for name in rng.sample(sorted(data["opt"]), 2):
                    data["opt"][name] = rng.choice((-(1 << 31), -7, -1, 0, 1, 2, 60, 1000, (1 << 31) - 1, 1 << 40))
                data["log"] = [[rng.choice((0, 0, 1, 5, 6)), rng.randint(-1, 3)] for _ in range(30)]
                data["in"] = zlib.compress(rng.randbytes(20 * 200))
            try:
                played += play(data, 200) > 1
            except ValueError:
                pass
        self.assertGreater(played, 300)

    def test_host_watches_its_own_match(self):
        # a station hosts a match, lets the computer play every seat (its own too) and
        # watches; the spectator views work for it like for anyone watching
        sim, gms = setup(n=3, seed=4)
        try:
            mid = gms[0].host("arena", players=4, shrink_start_s=3, shrink_len_s=12, time_limit_s=40)
            seen(sim, gms, mid)
            for seat in range(4):
                gms[0].set_ai_seat(mid, seat)
            gms[1].watch(mid)
            sim.run(0.5)
            self.assertTrue(gms[0].start(mid))
            host = gms[0].hosting[mid]
            self.assertIsNone(gms[0].joined[mid].seat)
            self.assertTrue(run_with(sim, lambda now: None, lambda: host.state == "ended", 60))
            sim.run(1.0)
            rep = protocol.Replay(gms[0].replays[mid])
            clips = check_knockouts(self, gms, mid, rep, spectator=1)
            self.assertGreaterEqual(len(clips), 1)
            # the same knockouts cut from the replay file, as the app's replay player does
            rec = protocol.KnockoutRecorder()
            for a in rep.arena():
                rec.add(a.copy())
            self.assertEqual([(c.tick, c.killer, c.victim) for c in rec.clips],
                             [(c.tick, c.killer, c.victim) for c in clips])
        finally:
            sim.close()

    def test_host_leaves(self):
        sim, gms = setup(n=3, seed=11)
        gone = set()
        sim.alive = lambda i: i not in gone
        try:
            mid = gms[0].host("arena", players=2)
            seen(sim, gms, mid)
            gms[1].join(mid, 1)
            gms[2].watch(mid)
            sim.run(0.5)
            gms[1].ready(mid)
            sim.run(0.5)
            gms[0].start(mid)
            sim.run(3.0)
            gone.add(0)
            sim.net.set_mac(0, False)
            self.assertTrue(sim.run_until(lambda: gms[1].matches[mid].state == "ended"
                                          and gms[2].matches[mid].state == "ended", 15))
            self.assertEqual(gms[2].matches[mid].result, {"why": "host left"})
        finally:
            sim.close()


if __name__ == "__main__":
    unittest.main()
