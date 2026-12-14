#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""App preferences other than the look (that is the theme): QML reads and writes
them as Prefs.<key> (Prefs is .map); every change is saved at once."""

import json
import os

from PySide6.QtCore import QObject
from PySide6.QtQml import QQmlPropertyMap

DEFAULTS = {
    "enterSends": True,        # Enter sends, Shift+Enter makes a new line
    "banners": True,           # in-app banners for messages in other chats
    "desktopNotify": True,     # system notifications while the window is in the background
    "notifyPreview": True,     # show message text in notifications
    "autoDownloadMB": 2.0,     # pictures and voice notes up to this size load by themselves
    "linkBadges": True,        # link quality bars next to people
    "clock24": True,
    "sendTyping": True,        # let others see when I am typing
    "sidebarWidth": 360,
    "lastChat": "",
    "recentEmoji": ["👍", "❤️", "😂", "🔥", "🎉", "😮", "🙏", "📡"],
}


class Prefs(QObject):
    def __init__(self, data_dir, parent=None):
        super().__init__(parent)
        self.path = os.path.join(data_dir, "prefs.json")
        self.map = QQmlPropertyMap(self)
        values = dict(DEFAULTS)
        try:
            with open(self.path) as f:
                values.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
        except (OSError, ValueError):
            pass
        for k, v in values.items():
            self.map.insert(k, v)
        self.map.valueChanged.connect(self._changed)
        self.listeners = []

    def get(self, key):
        v = self.map.value(key)
        return DEFAULTS.get(key) if v is None else _plain(v)

    def put(self, key, value):
        self.map.insert(key, value)
        self._changed(key, value)

    def _changed(self, key, value):
        self.save()
        for fn in self.listeners:
            fn(key, _plain(value))

    def save(self):
        d = {k: _plain(self.map.value(k)) for k in DEFAULTS}
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(d, f, indent=1, ensure_ascii=False)
        os.replace(tmp, self.path)


def _plain(v):
    if hasattr(v, "toVariant"):
        v = v.toVariant()
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    return v
