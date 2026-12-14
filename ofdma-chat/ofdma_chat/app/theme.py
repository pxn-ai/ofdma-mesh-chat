#
# SPDX-License-Identifier: GPL-3.0-or-later
#
"""Themes: every look of the app comes from these tokens, so a theme is one dict.

QML reads them as Theme.<key> (a QQmlPropertyMap, so a change shows at once).
Built-in themes can be copied and edited; custom ones are JSON files in the data
folder.
"""

import json
import os

from PySide6.QtCore import QObject, Signal, Slot, Property
from PySide6.QtQml import QQmlPropertyMap

# token -> (kind, label) for the theme editor
TOKENS = {
    "dark": ("bool", "Dark"),
    "bg": ("color", "Background"),
    "surface": ("color", "Panels"),
    "surface2": ("color", "Raised panels"),
    "text": ("color", "Text"),
    "textDim": ("color", "Secondary text"),
    "accent": ("color", "Accent"),
    "accent2": ("color", "Accent gradient end"),
    "onAccent": ("color", "Text on accent"),
    "bubbleOut": ("color", "My bubbles"),
    "bubbleOut2": ("color", "My bubbles gradient end"),
    "bubbleOutText": ("color", "Text in my bubbles"),
    "bubbleIn": ("color", "Their bubbles"),
    "bubbleInText": ("color", "Text in their bubbles"),
    "divider": ("color", "Lines"),
    "online": ("color", "Online dot"),
    "danger": ("color", "Warnings"),
    "read": ("color", "Read ticks"),
    "fontFamily": ("font", "Font"),
    "fontScale": ("number", "Text size"),
    "radius": ("number", "Corner roundness"),
    "bubbleRadius": ("number", "Bubble roundness"),
    "bubbleTail": ("bool", "Bubble tails"),
    "bubbleShadow": ("bool", "Bubble shadows"),
    "wallpaper": ("choice", "Wallpaper"),
    "wallColor1": ("color", "Wallpaper colour 1"),
    "wallColor2": ("color", "Wallpaper colour 2"),
    "wallPattern": ("color", "Wallpaper pattern"),
    "wallOpacity": ("number", "Pattern strength"),
    "animation": ("number", "Animations (0 off, 1 calm, 2 lively)"),
    "sounds": ("choice", "Sound pack"),
    "volume": ("number", "Volume"),
    "density": ("number", "Spacing (0.8 compact .. 1.2 roomy)"),
    "glass": ("bool", "Frosted glass panels"),
}

WALLPAPERS = ["none", "gradient", "waves", "dots", "circuit", "grid", "bubbles", "stars"]
SOUND_PACKS = ["Soft", "Glass", "Retro", "Wood", "Off"]

BASE = {
    "dark": True, "fontFamily": "", "fontScale": 1.0, "radius": 14, "bubbleRadius": 18,
    "bubbleTail": True, "bubbleShadow": True, "wallpaper": "waves", "wallOpacity": 0.5,
    "animation": 2, "sounds": "Soft", "volume": 0.7, "density": 1.0, "glass": True,
    "danger": "#ef4444", "online": "#22c55e", "onAccent": "#ffffff",
}

BUILTIN = {
    "Midnight": dict(BASE, bg="#0a0c13", surface="#10131c", surface2="#171b27", text="#eceef6",
                     textDim="#8b91a7", accent="#7b6fff", accent2="#38bdf8", bubbleOut="#6656f5",
                     bubbleOut2="#9d4cf0", bubbleOutText="#ffffff", bubbleIn="#1b2030",
                     bubbleInText="#eceef6", divider="#232838", read="#7dd3fc", radius=16,
                     bubbleRadius=20, wallOpacity=0.32,
                     wallColor1="#0a0c13", wallColor2="#0f1326", wallPattern="#7b6fff"),
    "Daylight": dict(BASE, dark=False, bg="#eef2f7", surface="#ffffff", surface2="#f4f6fb",
                     text="#111827", textDim="#6b7280", accent="#2563eb", accent2="#06b6d4",
                     bubbleOut="#2563eb", bubbleOut2="#3b82f6", bubbleOutText="#ffffff",
                     bubbleIn="#ffffff", bubbleInText="#111827", divider="#e5e7eb", read="#a5f3fc",
                     wallColor1="#e8eef7", wallColor2="#f6f8fc", wallPattern="#93c5fd",
                     wallpaper="dots", glass=False),
    "Aurora": dict(BASE, bg="#07130f", surface="#0d1f19", surface2="#132a22", text="#e7fff6",
                   textDim="#86b5a3", accent="#10b981", accent2="#a855f7", bubbleOut="#059669",
                   bubbleOut2="#7c3aed", bubbleOutText="#ffffff", bubbleIn="#14302a",
                   bubbleInText="#e7fff6", divider="#1d3b33", read="#f0abfc",
                   wallColor1="#04110d", wallColor2="#1a0f2e", wallPattern="#34d399",
                   wallpaper="stars"),
    "Sunset": dict(BASE, bg="#1a0f12", surface="#24141a", surface2="#311b23", text="#fff1ea",
                   textDim="#c49a8f", accent="#f97316", accent2="#ec4899", bubbleOut="#ea580c",
                   bubbleOut2="#db2777", bubbleOutText="#ffffff", bubbleIn="#3a2129",
                   bubbleInText="#fff1ea", divider="#432631", read="#fde68a",
                   wallColor1="#2a0f1a", wallColor2="#3b1a0f", wallPattern="#fb923c",
                   wallpaper="bubbles", sounds="Glass"),
    "Ocean": dict(BASE, bg="#03141f", surface="#082232", surface2="#0c2f44", text="#e0f7ff",
                  textDim="#7fb3c9", accent="#0ea5e9", accent2="#2dd4bf", bubbleOut="#0284c7",
                  bubbleOut2="#0d9488", bubbleOutText="#ffffff", bubbleIn="#0e3550",
                  bubbleInText="#e0f7ff", divider="#12405c", read="#99f6e4",
                  wallColor1="#021019", wallColor2="#06283a", wallPattern="#38bdf8",
                  wallpaper="waves"),
    "Terminal": dict(BASE, bg="#000000", surface="#060d06", surface2="#0b170b", text="#a7f3a0",
                     textDim="#4f8a4a", accent="#22c55e", accent2="#84cc16", bubbleOut="#0f2e12",
                     bubbleOut2="#123a16", bubbleOutText="#b9fbb3", bubbleIn="#0a1a0b",
                     bubbleInText="#a7f3a0", divider="#16301a", read="#fef08a",
                     onAccent="#001a00", fontFamily="DejaVu Sans Mono", radius=4, bubbleRadius=4,
                     bubbleTail=False, bubbleShadow=False, wallpaper="grid", wallColor1="#000000",
                     wallColor2="#020a02", wallPattern="#22c55e", wallOpacity=0.35, sounds="Retro",
                     glass=False),
    "Rose": dict(BASE, dark=False, bg="#fff1f2", surface="#ffffff", surface2="#fff7f8",
                 text="#3f0d1a", textDim="#9f5a6b", accent="#e11d48", accent2="#f472b6",
                 bubbleOut="#e11d48", bubbleOut2="#f43f5e", bubbleOutText="#ffffff",
                 bubbleIn="#ffffff", bubbleInText="#3f0d1a", divider="#fbd5db", read="#fde68a",
                 wallColor1="#ffe4e6", wallColor2="#fdf2f8", wallPattern="#fda4af",
                 wallpaper="bubbles", glass=False, sounds="Glass"),
    "Mono": dict(BASE, dark=False, bg="#f5f5f5", surface="#ffffff", surface2="#fafafa",
                 text="#000000", textDim="#555555", accent="#000000", accent2="#444444",
                 bubbleOut="#111111", bubbleOut2="#333333", bubbleOutText="#ffffff",
                 bubbleIn="#ffffff", bubbleInText="#000000", divider="#d4d4d4", read="#9ca3af",
                 wallColor1="#f5f5f5", wallColor2="#ffffff", wallPattern="#000000",
                 wallpaper="grid", wallOpacity=0.2, radius=6, bubbleRadius=10, glass=False,
                 sounds="Wood"),
}

DEFAULT = "Midnight"


class Theme(QObject):
    """Holds the current theme; QML binds to .map (registered as "Theme")."""

    changed = Signal()
    namesChanged = Signal()

    def __init__(self, data_dir, parent=None):
        super().__init__(parent)
        self.dir = os.path.join(data_dir, "themes")
        os.makedirs(self.dir, exist_ok=True)
        self.map = QQmlPropertyMap(self)
        self._name = DEFAULT
        self._values = dict(BUILTIN[DEFAULT])
        cur = os.path.join(data_dir, "theme.json")
        self.cur_path = cur
        try:
            with open(cur) as f:
                d = json.load(f)
            self._name = d.get("name", DEFAULT)
            self._values = self._complete(d.get("values", {}))
        except (OSError, ValueError):
            pass
        self._push()

    @staticmethod
    def _complete(values):
        out = dict(BUILTIN[DEFAULT])
        out.update({k: v for k, v in values.items() if k in TOKENS})
        return out

    def _push(self):
        for k, v in self._values.items():
            self.map.insert(k, v)
        self.map.insert("name", self._name)
        self.changed.emit()

    def _save(self):
        tmp = self.cur_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"name": self._name, "values": self._values}, f, indent=1)
        os.replace(tmp, self.cur_path)

    def get(self, key):
        return self._values.get(key)

    @Slot(result="QVariantList")
    def names(self):
        custom = sorted(f[:-5] for f in os.listdir(self.dir) if f.endswith(".json"))
        return list(BUILTIN) + [c for c in custom if c not in BUILTIN]

    @Slot(str, result="QVariantMap")
    def preview(self, name):
        return self._load(name) or {}

    def _load(self, name):
        if name in BUILTIN:
            return dict(BUILTIN[name])
        try:
            with open(os.path.join(self.dir, _safe(name) + ".json")) as f:
                return self._complete(json.load(f))
        except (OSError, ValueError):
            return None

    @Slot(str)
    def apply(self, name):
        v = self._load(name)
        if v is None:
            return
        self._name = name
        self._values = v
        self._push()
        self._save()

    @Slot(str, "QVariant")
    def set(self, key, value):
        if key not in TOKENS:
            return
        kind = TOKENS[key][0]
        if kind == "number":
            value = float(value)
        elif kind == "bool":
            value = bool(value)
        else:
            value = str(value)
        if self._values.get(key) == value:
            return
        self._values[key] = value
        self.map.insert(key, value)
        if self._name in BUILTIN:  # editing a built-in theme makes a copy
            self._name = self._name + " (mine)"
            self.map.insert("name", self._name)
        self.changed.emit()
        self._save()

    @Slot(str, result=bool)
    def saveAs(self, name):
        name = _safe(name.strip())
        if not name or name in BUILTIN:
            return False
        with open(os.path.join(self.dir, name + ".json"), "w") as f:
            json.dump(self._values, f, indent=1)
        self._name = name
        self.map.insert("name", name)
        self._save()
        self.namesChanged.emit()
        return True

    @Slot(str, result=bool)
    def remove(self, name):
        if name in BUILTIN:
            return False
        try:
            os.remove(os.path.join(self.dir, _safe(name) + ".json"))
        except OSError:
            return False
        self.namesChanged.emit()
        return True

    @Slot(result="QVariantList")
    def tokens(self):
        return [{"key": k, "kind": kind, "label": label} for k, (kind, label) in TOKENS.items()]

    @Slot(result="QVariantList")
    def wallpapers(self):
        return list(WALLPAPERS)

    @Slot(result="QVariantList")
    def soundPacks(self):
        return list(SOUND_PACKS)

    def _get_name(self):
        return self._name

    nameProp = Property(str, _get_name, notify=changed)


def _safe(name):
    return "".join(c for c in name if c.isalnum() or c in " -_()")[:40]
