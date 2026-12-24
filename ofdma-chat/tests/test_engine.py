import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import Sim, ALL  # noqa: E402
from ofdma_chat.engine import direct_id  # noqa: E402


def texts(sim, i, cid):
    return [m["text"] for m in sim.engines[i].store.messages(cid, limit=100000)]


class TestChat(unittest.TestCase):
    def setUp(self):
        self.sim = None

    def tearDown(self):
        if self.sim:
            self.sim.close()

    def start(self, n=5, **kw):
        self.sim = Sim(n, **kw)
        ok = self.sim.run_until(lambda: all(len([c for c in e.station_of if e.is_present(c)]) == n - 1
                                            for e in self.sim.engines), 10)
        self.assertTrue(ok, "stations did not find each other")
        return self.sim

    def test_group_chat_five_stations(self):
        sim = self.start(5)
        e = sim.engines
        gid = e[0].create_group("Friends", [sim.iid(i) for i in range(5)])
        sim.run(0.5)
        for i in range(5):
            ch = e[i].store.chat(gid)
            self.assertIsNotNone(ch, "station %d does not know the group" % i)
            self.assertEqual(ch["title"], "Friends")
            self.assertEqual(sorted(ch["members"]), sorted(sim.iid(i) for i in range(5)))
        for k in range(3):
            for i in range(5):
                e[i].send_text(gid, "hello %d from %d" % (k, i))
                sim.run(0.05)
        sim.run(1.0)
        ref = sim.history(0, gid)
        self.assertEqual(len([h for h in ref if h[3] != "sys"]), 15)
        for i in range(1, 5):
            self.assertEqual(sim.history(i, gid), ref)
        # ticks: delivered everywhere, then read once everyone looked
        m = e[0].store.messages(gid)[-1]
        mine = [x for x in e[0].store.messages(gid) if x["origin"] == sim.iid(0)]
        self.assertTrue(all(e[0].message_status(x) == "delivered" for x in mine),
                        [e[0].message_status(x) for x in mine])
        for i in range(1, 5):
            e[i].set_viewing(gid)
        sim.run(1.0)
        self.assertTrue(all(e[0].message_status(x) == "read" for x in mine))
        self.assertEqual(set(e[0].receipt_detail(mine[0]).values()), {"read"})
        # typing
        e[2].set_typing(gid, "typing")
        sim.run(0.3)
        self.assertEqual(e[0].typing(gid), [(sim.iid(2), "typing")])
        sim.run(6.0)
        self.assertEqual(e[0].typing(gid), [], "typing must expire")
        # reactions, edit, delete, pin, poll
        key = (m["origin"], m["n"])
        e[1].react(gid, key, "👍")
        e[3].react(gid, key, "👍")
        e[4].react(gid, key, "🔥")
        e[3].react(gid, key, "👍", on=False)
        author = [i for i in range(5) if sim.iid(i) == m["origin"]][0]
        e[author].edit(gid, key, "edited!")
        first = [x for x in e[0].store.messages(gid) if x["kind"] != "sys"][0]
        a0 = [i for i in range(5) if sim.iid(i) == first["origin"]][0]
        e[a0].delete(gid, (first["origin"], first["n"]))
        e[2].pin(gid, key)
        poll = e[1].send_poll(gid, "Pizza?", ["yes", "no", "maybe"])
        sim.run(0.5)
        for i in range(5):
            e[i].vote(gid, poll[1:], [i % 3])
        sim.run(1.0)
        ref = sim.history(0, gid)
        for i in range(1, 5):
            self.assertEqual(sim.history(i, gid), ref)
        last = e[4].store.message(gid, *key)
        self.assertEqual(last["text"], "edited!")
        self.assertTrue(last["pinned"])
        on = {k: sorted(o for o, (v, t) in d.items() if v) for k, d in last["reactions"].items()}
        self.assertEqual(on["👍"], [str(sim.iid(1))])
        self.assertEqual(on["🔥"], [str(sim.iid(4))])
        self.assertTrue(e[2].store.message(gid, first["origin"], first["n"])["deleted"])
        pm = e[3].store.message(gid, *poll[1:])
        self.assertEqual(sorted(v[0][0] for v in pm["votes"].values()), [0, 0, 1, 1, 2])
        # a non-author cannot edit or delete
        other = (a0 + 1) % 5
        e[other].edit(gid, key, "hijack") if sim.iid(other) != key[0] else None
        sim.run(0.5)
        self.assertEqual(e[0].store.message(gid, *key)["text"], "edited!")

    def test_group_admin_rules(self):
        sim = self.start(5)
        e = sim.engines
        iid = [sim.iid(i) for i in range(5)]
        gid = e[0].create_group("Club", iid[:3], about="first rule")
        sim.run(0.5)
        self.assertIsNone(e[3].store.chat(gid), "3 is not in the group")
        self.assertEqual(e[1].store.chat(gid)["admins"], [iid[0]])
        self.assertEqual(e[2].store.chat(gid)["about"], "first rule")
        e[1].add_members(gid, [iid[3]])  # not an admin: refused everywhere
        sim.run(0.5)
        self.assertNotIn(iid[3], e[2].members(gid))
        e[0].set_admin(gid, iid[1])
        sim.run(0.5)
        e[1].add_members(gid, [iid[3], iid[4]])
        e[2].update_group(gid, name="Book club")
        sim.run(0.5)
        e[3].send_text(gid, "thanks for adding me")
        sim.run(0.5)
        for i in range(5):
            ch = e[i].store.chat(gid)
            self.assertEqual(ch["members"], sorted(iid), i)
            self.assertEqual(ch["title"], "Book club")
            self.assertEqual(ch["admins"], sorted(iid[:2]))
        # station 4 away; meanwhile it is removed and others talk
        sim.net.set_radio(4, False)
        sim.run(2.0)
        e[1].remove_members(gid, [iid[4]])
        sim.run(0.5)
        e[0].send_text(gid, "4 cannot read this")
        e[2].leave_group(gid)
        sim.run(1.0)
        e[1].remove_members(gid, [iid[0]])  # the creator cannot be removed by others
        sim.run(1.0)
        sim.net.set_radio(4, True)
        ok = sim.run_until(lambda: iid[4] not in e[4].members(gid), 40)
        self.assertTrue(ok, "a removed member must learn it was removed")
        sim.run(5.0)
        self.assertNotIn("4 cannot read this", texts(sim, 4, gid))
        for i in (0, 1, 3):
            self.assertEqual(e[i].members(gid), sorted([iid[0], iid[1], iid[3]]))
        ref = sim.history(0, gid)
        self.assertEqual(sim.history(1, gid), ref)
        self.assertEqual(sim.history(3, gid), ref)
        ops = [m["sys"]["op"] for m in e[3].store.messages(gid) if m["kind"] == "sys"]
        self.assertEqual(ops, ["create", "adm", "add", "info", "rm", "leave"])
        # the creator leaving hands admin to whoever is left
        e[0].leave_group(gid)
        e[1].leave_group(gid)
        sim.run(1.0)
        self.assertEqual(e[3].store.chat(gid)["admins"], [iid[3]])

    def test_direct_chat_and_all_channel(self):
        sim = self.start(3)
        e = sim.engines
        cid = e[0].open_direct(sim.iid(2))
        self.assertEqual(cid, direct_id(sim.iid(0), sim.iid(2)))
        e[0].send_text(cid, "psst")
        e[1].send_text(ALL, "hi everyone")
        sim.run(1.0)
        self.assertEqual(texts(sim, 2, cid), ["psst"])
        self.assertIsNone(e[1].store.chat(cid), "station 1 must not see a chat between 0 and 2")
        for i in range(3):
            self.assertEqual(texts(sim, i, ALL), ["hi everyone"])
        self.assertEqual(e[2].store.chat(cid)["unread"], 1)
        self.assertEqual([x[0] for x in sim.events[2] if x[0] == "incoming"], ["incoming", "incoming"])
        e[2].mark_read(cid)
        sim.run(0.5)
        self.assertEqual(e[0].message_status(e[0].store.messages(cid)[0]), "read")

    def test_catch_up_after_being_away(self):
        sim = self.start(5)
        e = sim.engines
        gid = e[0].create_group("Crew", [sim.iid(i) for i in range(5)])
        sim.run(0.5)
        sim.net.set_radio(3, False)  # station 3's antenna off for a minute
        sim.run(2.0)
        d03 = e[0].open_direct(sim.iid(3))
        for k in range(20):
            e[k % 5 if k % 5 != 3 else 4].send_text(gid, "while 3 was away %d" % k)
            e[1].send_text(ALL, "all %d" % k)
            if k % 4 == 0:
                e[0].send_text(d03, "for 3 only %d" % k)
            sim.run(1.0)
        late = e[1].create_group("Late group", [sim.iid(1), sim.iid(3)])
        e[1].send_text(late, "welcome")
        # station 3 writes while away
        e[3].send_text(gid, "I am offline but typing anyway")
        e[3].react(gid, (sim.iid(0), 1), "❤️")
        sim.run(40.0)
        sim.net.set_radio(3, True)
        t0 = sim.clock.t
        cids = [gid, ALL, d03, late]
        ok = sim.run_until(lambda: all(sim.history(i, c) == sim.history(0 if c != late else 1, c)
                                       for i in range(5) for c in cids
                                       if sim.iid(i) in e[0 if c != late else 1].members(c)), 60)
        self.assertTrue(ok, "histories did not converge within a minute")
        self.assertLess(sim.clock.t - t0, 30, "catch-up took %.1f s" % (sim.clock.t - t0))
        self.assertIn("welcome", texts(sim, 3, late))
        self.assertIn("I am offline but typing anyway", texts(sim, 0, gid))
        mine = [x for x in e[3].store.messages(gid) if x["origin"] == sim.iid(3)]
        sim.run(2.0)
        self.assertEqual([e[3].message_status(x) for x in mine], ["delivered"])

    def test_events_before_their_message(self):
        sim = self.start(2)
        e = sim.engines
        # build events at station 0 without sending (station 1 unreachable)
        sim.net.set_mac(0, False)
        sim.run(0.2)
        m = e[0].send_text(ALL, "original")
        e[0].edit(ALL, m[1:], "changed")
        e[0].react(ALL, m[1:], "😂")
        e[0].pin(ALL, m[1:])
        recs = [(o, n, ts, t, b) for o, n, ts, t, b in e[0].store.events_after(ALL, {})]
        from ofdma_chat import wire
        for o, n, ts, t, b in reversed(recs):  # newest first: the message arrives last
            e[1]._receive_event({"c": ALL, "o": o, "n": n, "ts": ts, "t": t, "b": wire.unpackb(b)}, 0, False)
        got = e[1].store.message(ALL, *m[1:])
        self.assertEqual(got["text"], "changed")
        self.assertTrue(got["pinned"])
        self.assertIn("😂", got["reactions"])

    def test_persistence_and_restart(self):
        sim = self.start(2)
        e = sim.engines
        iid = sim.iid(1)
        e[0].send_text(ALL, "before restart")
        sim.run(1.0)
        sim.restart_app(1)
        self.assertEqual(sim.engines[1].iid, iid)
        self.assertEqual(texts(sim, 1, ALL), ["before restart"])
        sim.run(1.0)
        sim.engines[0].send_text(ALL, "after restart")
        ok = sim.run_until(lambda: texts(sim, 1, ALL) == ["before restart", "after restart"], 15)
        self.assertTrue(ok, texts(sim, 1, ALL))

    def test_mac_restart_and_composed_while_disconnected(self):
        sim = self.start(3)
        e = sim.engines
        sim.net.set_mac(2, False)
        sim.run(0.5)
        e[2].send_text(ALL, "queued while my MAC was down")
        sim.run(3.0)
        sim.net.set_mac(2, True)
        ok = sim.run_until(lambda: "queued while my MAC was down" in texts(sim, 0, ALL)
                           and "queued while my MAC was down" in texts(sim, 1, ALL), 20)
        self.assertTrue(ok)

    def test_files_and_resume(self):
        sim = self.start(3)
        e = sim.engines
        rng = random.Random(4)
        data = bytes(rng.getrandbits(8) for _ in range(300000))
        key = e[0].send_file(ALL, data, kind="file", name="big.bin")
        sim.run(1.0)
        m = e[1].store.message(ALL, *key[1:])
        fid = m["att"]["f"]
        self.assertFalse(e[1].file_state(fid)[1], "files are not loaded by themselves")
        e[1].download(ALL, *key[1:])
        e[2].download(ALL, *key[1:])
        # station 0 goes away halfway: 2 resumes from 1 once 1 has it, or from 0 later
        sim.run_until(lambda: e[2].file_state(fid)[0] > 0.3, 20)
        sim.net.set_radio(0, False)
        sim.run(15.0)
        sim.net.set_radio(0, True)
        ok = sim.run_until(lambda: e[1].file_state(fid)[1] and e[2].file_state(fid)[1], 60)
        self.assertTrue(ok, (e[1].file_state(fid), e[2].file_state(fid)))
        self.assertEqual(e[2].blob_bytes(fid), data)
        # a small image comes with the message
        img = bytes(rng.getrandbits(8) for _ in range(20000))
        k2 = e[2].send_file(ALL, img, kind="image", name="cat.jpg", mime="image/jpeg",
                            meta={"w": 64, "h": 48, "th": b"\xff\xd8thumb"})
        sim.run(1.5)
        m2 = e[0].store.message(ALL, *k2[1:])
        self.assertTrue(e[0].file_state(m2["att"]["f"])[1])
        self.assertEqual(m2["att"]["th"], b"\xff\xd8thumb".hex())

    def test_small_files_go_on_the_air_once(self):
        # they are sent along with the message: whoever hears it keeps them and asks for
        # nothing. A station that was away asks for the pictures it missed
        sim = self.start(5)
        e = sim.engines
        sim.net.set_radio(4, False)
        sim.run(12.0)
        e[3].auto_download = 0  # "never" in the settings: pictures wait for a tap
        for kind, name in (("image", "cat.jpg"), ("voice", "note.opus"), ("file", "Ludo replay.ofr")):
            data = os.urandom(20000)
            before = sim.net.bytes[0]
            key = e[0].send_file(ALL, data, kind=kind, name=name)[1:]
            sim.run(8.0)
            self.assertLess(sim.net.bytes[0] - before, 23000)
            fid = e[1].store.message(ALL, *key)["att"]["f"]
            self.assertEqual([x.blob_bytes(fid) == data for x in e[1:4]], [True, True, kind == "file"])
        # a tiny file can overtake its message
        tiny = [e[0].send_file(ALL, os.urandom(200), name="%d.ofr" % k)[1:] for k in range(20)]
        sim.run(1.0)
        for x in e[1:4]:
            self.assertTrue(all(x.file_state(x.store.message(ALL, *k)["att"]["f"])[1] for k in tiny))
        self.assertEqual(e[0].stats["file_requests"], 0)
        sim.net.set_radio(4, True)
        sim.run(10.0)
        got = {m["kind"]: e[4].file_state(m["att"]["f"])[1] for m in e[4].store.messages(ALL) if m["att"]}
        self.assertEqual(got, {"image": True, "voice": True, "file": False})  # a file waits for a tap

    def test_search_drafts_schedule(self):
        sim = self.start(2)
        e = sim.engines
        e[0].send_text(ALL, "the quick brown fox")
        e[0].send_text(ALL, "jumps over the lazy dog")
        sim.run(0.5)
        self.assertEqual([m["text"] for m in e[1].store.search("lazy")], ["jumps over the lazy dog"])
        self.assertEqual([m["text"] for m in e[1].store.search("qui")], ["the quick brown fox"])
        e[0].set_draft(ALL, "half written")
        self.assertEqual(e[0].store.chat(ALL)["draft"], "half written")
        e[0].schedule(ALL, "good morning", sim.clock.t + 5)
        sim.run(3.0)
        self.assertNotIn("good morning", texts(sim, 1, ALL))
        sim.run(3.0)
        self.assertIn("good morning", texts(sim, 1, ALL))

    def test_lossy_network(self):
        sim = self.start(4, loss=0.3, seed=7)
        e = sim.engines
        for k in range(40):
            e[k % 4].send_text(ALL, "lossy %d" % k)
            sim.run(0.1)
        ok = sim.run_until(lambda: all(len(texts(sim, i, ALL)) == 40 for i in range(4)), 30)
        self.assertTrue(ok, [len(texts(sim, i, ALL)) for i in range(4)])


class TestConvergence(unittest.TestCase):
    """Random actions and outages; once calm, every station shows the same history."""

    @staticmethod
    def run_seed(seed, n=5, seconds=90.0):
        rng = random.Random(seed)
        sim = Sim(n, seed=seed, loss=rng.choice([0.0, 0.1, 0.3]))
        try:
            sim.run(3.0)
            groups = []
            calm_at = sim.clock.t + seconds
            while sim.clock.t < calm_at:
                if rng.random() < 0.01:
                    s = rng.randrange(n)
                    if rng.random() < 0.5:
                        sim.net.set_radio(s, not sim.net.radio[s])
                    else:
                        sim.net.set_mac(s, not sim.net.mac_on[s])
                if rng.random() < 0.002:
                    sim.restart_app(rng.randrange(n))
                if rng.random() < 0.15:
                    TestConvergence.act(sim, rng, n, groups, seed)
                sim.step()
            for s in range(n):
                sim.net.set_radio(s, True)
                sim.net.set_mac(s, True)
            t0 = sim.clock.t
            ok = sim.run_until(lambda: TestConvergence.same(sim, n, groups), 150)
            took = sim.clock.t - t0
            # images load by themselves at every member that shows them
            def images_loaded():
                for i in range(n):
                    e = sim.engines[i]
                    for c in [ALL] + groups:
                        if e.store.chat(c) is None:
                            continue
                        for m in e.store.messages(c, limit=100000):
                            if m["kind"] == "image" and m["att"] and not e.file_state(m["att"]["f"])[1]:
                                return False
                return True
            files_ok = sim.run_until(images_loaded, 60) or images_loaded()
            errors = sum(e.stats["errors"] for e in sim.engines)
            return ok, files_ok, errors, took
        finally:
            sim.close()

    @staticmethod
    def act(sim, rng, n, groups, seed):
        i = rng.randrange(n)
        ei = sim.engines[i]
        mine = [g for g in groups if ei.store.chat(g) and ei.iid in ei.members(g)]
        chats = [ALL] + mine + [c["id"] for c in ei.store.chats() if c["kind"] == "direct"]
        cid = rng.choice(chats)
        act = rng.random()
        msgs = [m for m in ei.store.messages(cid, limit=50) if m["kind"] != "sys"]
        if act < 0.04 and len(groups) < 4:
            mem = rng.sample([sim.iid(j) for j in range(n)], rng.randint(2, n))
            groups.append(ei.create_group("G%d" % len(groups), mem))
        elif act < 0.08 and mine:
            g = rng.choice(mine)
            others = [sim.iid(j) for j in range(n) if j != i]
            a = rng.random()
            if a < 0.3:
                ei.add_members(g, rng.sample(others, rng.randint(1, 2)))
            elif a < 0.5:
                ei.remove_members(g, [rng.choice(others)])
            elif a < 0.65:
                ei.set_admin(g, rng.choice(ei.members(g)), on=rng.random() < 0.7)
            elif a < 0.75:
                ei.leave_group(g)
            else:
                ei.update_group(g, name="G%d" % rng.randrange(100))
        elif act < 0.11:
            others = [c for c in ei.station_of]
            if others:
                ei.open_direct(rng.choice(others))
        elif act < 0.13:
            ei.send_poll(cid, "Q%d" % rng.randrange(100), ["a", "b", "c"], multi=rng.random() < 0.5)
        elif act < 0.15:
            size = rng.choice([3000, 20000, 90000])
            ei.send_file(cid, bytes(rng.getrandbits(8) for _ in range(size)), kind="image",
                         name="p.jpg", mime="image/jpeg", meta={"w": 10, "h": 10})
        elif act < 0.6 or not msgs:
            ei.send_text(cid, "s%d m%d" % (seed, rng.randrange(10 ** 6)))
        else:
            m = rng.choice(msgs)
            key = (m["origin"], m["n"])
            a = rng.random()
            if m["kind"] == "poll" and a < 0.3:
                ei.vote(cid, key, rng.sample(range(3), rng.randint(0, 2)))
            elif a < 0.4:
                ei.react(cid, key, rng.choice("👍🔥😂"), on=rng.random() < 0.8)
            elif a < 0.6 and m["origin"] == ei.iid:
                ei.edit(cid, key, "edit %d" % rng.randrange(1000))
            elif a < 0.7 and m["origin"] == ei.iid:
                ei.delete(cid, key)
            elif a < 0.85:
                ei.pin(cid, key, on=rng.random() < 0.7)
            else:
                ei.mark_read(cid)

    @staticmethod
    def same(sim, n, groups):
        for c in [ALL] + groups:
            ref = None
            for i in range(n):
                ei = sim.engines[i]
                if c != ALL and sim.iid(i) not in ei.members(c):
                    continue
                h = sim.history(i, c)
                if ref is None:
                    ref = h
                elif h != ref:
                    return False
        for i in range(n):
            for c in sim.engines[i].store.chats():
                if c["kind"] != "direct":
                    continue
                a, b = (int(x) for x in c["id"].split(":")[1:])
                j = [k for k in range(n) if sim.iid(k) == (b if a == sim.iid(i) else a)]
                if j and sim.history(i, c["id"]) != sim.history(j[0], c["id"]):
                    return False
        return True

    def test_random_storms(self):
        bad = []
        for seed in range(1, 7):
            ok, files_ok, errors, took = self.run_seed(seed, seconds=60.0)
            if not ok or not files_ok or errors or took > 45:
                bad.append((seed, ok, files_ok, errors, round(took, 1)))
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
