#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Small helpers shared by the app's models: names, colours, times, previews."""

import datetime

# avatar gradients (start, end); a contact's colour is an index into this list
PALETTE = [("#6366f1", "#22d3ee"), ("#f43f5e", "#f97316"), ("#10b981", "#06b6d4"),
           ("#a855f7", "#ec4899"), ("#f59e0b", "#ef4444"), ("#3b82f6", "#8b5cf6"),
           ("#14b8a6", "#84cc16"), ("#e11d48", "#a855f7"), ("#0ea5e9", "#6366f1"),
           ("#d946ef", "#f43f5e")]


def color_index(iid, chosen=""):
    try:
        k = int(chosen)
        if 0 <= k < len(PALETTE):
            return k
    except (TypeError, ValueError):
        pass
    return (int(iid) * 2654435761 >> 7) % len(PALETTE) if iid is not None else 0


def initials(name):
    parts = [p for p in str(name).replace("_", " ").split() if p]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper() if not parts[0][:1].isdigit() else parts[0][:2]
    return (parts[0][:1] + parts[-1][:1]).upper()


def time_label(ts, now=None):
    """Chat list style: 14:05 today, Yesterday, Mon this week, else 12 Nov."""
    if not ts:
        return ""
    now = now or datetime.datetime.now().timestamp()
    d = datetime.datetime.fromtimestamp(ts)
    today = datetime.datetime.fromtimestamp(now).date()
    if d.date() == today:
        return _hm(d)
    delta = (today - d.date()).days
    if delta == 1:
        return "Yesterday"
    if 1 < delta < 7:
        return d.strftime("%a")
    if d.year == datetime.datetime.fromtimestamp(now).year:
        return d.strftime("%-d %b")
    return d.strftime("%-d %b %Y")


def day_label(ts, now=None):
    """Date chip in a chat: Today, Yesterday, Monday, 12 November 2026."""
    now = now or datetime.datetime.now().timestamp()
    d = datetime.datetime.fromtimestamp(ts).date()
    today = datetime.datetime.fromtimestamp(now).date()
    delta = (today - d).days
    if delta == 0:
        return "Today"
    if delta == 1:
        return "Yesterday"
    if 1 < delta < 7:
        return datetime.datetime.fromtimestamp(ts).strftime("%A")
    return datetime.datetime.fromtimestamp(ts).strftime("%-d %B %Y")


def day_key(ts):
    return datetime.datetime.fromtimestamp(ts).date().toordinal()


CLOCK24 = [True]
ME = [None]  # this app's install id (set by the backend)


def _hm(d):
    if CLOCK24[0]:
        return d.strftime("%H:%M")
    return d.strftime("%I:%M %p").lstrip("0")


def clock_label(ts):
    return _hm(datetime.datetime.fromtimestamp(ts)) if ts else ""


def size_label(n):
    n = float(n or 0)
    for unit in ("B", "kB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return ("%d %s" if unit == "B" else "%.1f %s") % (n, unit)
        n /= 1000.0
    return ""


def duration_label(s):
    s = int(round(float(s or 0)))
    return "%d:%02d" % (s // 60, s % 60)


def last_seen_label(ts, now=None):
    if not ts:
        return "not seen yet"
    now = now or datetime.datetime.now().timestamp()
    gap = now - ts
    if gap < 60:
        return "last seen just now"
    if gap < 3600:
        return "last seen %d min ago" % (gap // 60)
    d = datetime.datetime.fromtimestamp(ts)
    if d.date() == datetime.datetime.fromtimestamp(now).date():
        return "last seen today at %s" % _hm(d)
    if (datetime.datetime.fromtimestamp(now).date() - d.date()).days == 1:
        return "last seen yesterday at %s" % _hm(d)
    return "last seen %s" % d.strftime("%-d %b")


def preview(m, name_of=None):
    """One line describing a message, for the chat list and replies."""
    if m is None:
        return ""
    if m.get("deleted"):
        return "🚫 This message was deleted"
    kind = m.get("kind")
    a = m.get("att") or {}
    if kind == "sys":
        return sys_text(m.get("sys") or {}, m.get("origin"), name_of)
    if kind == "image":
        return "📷 " + (m.get("text") or "Photo")
    if kind == "voice":
        return "🎤 Voice message (%s)" % duration_label(a.get("du", 0))
    if kind == "file":
        return "📄 " + str(a.get("nm", "File"))
    if kind == "poll":
        return "📊 " + str((m.get("poll") or {}).get("q", "Poll"))
    if kind == "game":
        g = a.get("game") or {}
        return ("⚔️ " if g.get("gm") == "arena" else "🎲 ") + str(g.get("nm") or "Game")
    if kind == "sticker":
        return "✨ Sticker"
    if kind == "call":
        t = "📞 " + call_text(a, m.get("origin") == ME[0] if ME[0] is not None else m.get("mine"))
        return t + (" (%s)" % duration_label(a.get("du", 0)) if a.get("call") == "answered" else "")
    t = str(m.get("text") or "")
    return t.split("\n", 1)[0][:120]


def call_text(a, mine=None):
    """"Voice call", "Missed voice call"... for a call message's attachment."""
    st = (a or {}).get("call", "")
    if st == "answered":
        return "Voice call"
    if st in ("missed", "no answer", "cancelled"):
        return "Missed voice call" if not mine else ("Voice call, no answer" if st != "cancelled"
                                                     else "Cancelled voice call")
    if st == "declined":
        return "Declined voice call" if not mine else "Voice call declined"
    if st == "busy":
        return "Voice call, busy"
    if st == "unreachable":
        return "Voice call, not reachable"
    return "Voice call"


def sys_text(s, by, name_of=None):
    name_of = name_of or (lambda i: str(i))
    who = name_of(by)

    def names(lst):
        lst = [name_of(i) for i in (lst or [])]
        if len(lst) <= 1:
            return "".join(lst)
        return ", ".join(lst[:-1]) + " and " + lst[-1]

    op = s.get("op")
    if op == "create":
        return "%s created the group “%s”" % (who, s.get("name", ""))
    if op == "info":
        if "name" in s:
            return "%s renamed the group to “%s”" % (who, s["name"])
        if "icon" in s:
            return "%s changed the group picture" % who
        return "%s changed the group description" % who
    if op == "add":
        return "%s added %s" % (who, names(s.get("m")))
    if op == "rm":
        return "%s removed %s" % (who, names(s.get("m")))
    if op == "adm":
        return ("%s made %s admin" if s.get("on", True) else "%s dismissed %s as admin") % (who, names(s.get("m")))
    if op == "leave":
        return "%s left" % who
    return "%s changed the group" % who
