.pragma library
// Built-in sticker packs: a big emoji with its own animation.
var packs = [
    { id: "mesh", name: "Mesh crew", items: [
        { id: "wave", e: "👋", a: "wiggle" }, { id: "love", e: "😍", a: "pulse" }, { id: "lol", e: "😂", a: "bounce" },
        { id: "fire", e: "🔥", a: "flicker" }, { id: "party", e: "🥳", a: "bounce" }, { id: "cool", e: "😎", a: "tilt" },
        { id: "think", e: "🤔", a: "tilt" }, { id: "cry", e: "😭", a: "shake" }, { id: "ok", e: "👌", a: "pulse" },
        { id: "wow", e: "🤯", a: "pulse" }, { id: "sleep", e: "😴", a: "float" }, { id: "hug", e: "🤗", a: "wiggle" }] },
    { id: "radio", name: "Radio shack", items: [
        { id: "radio", e: "📡", a: "waves" }, { id: "rocket", e: "🚀", a: "fly" }, { id: "gg", e: "🏆", a: "shine" },
        { id: "dice", e: "🎲", a: "spin" }, { id: "sword", e: "⚔️", a: "shake" }, { id: "coffee", e: "☕", a: "float" },
        { id: "zap", e: "⚡", a: "flicker" }, { id: "satellite", e: "🛰️", a: "fly" }, { id: "bulb", e: "💡", a: "shine" },
        { id: "battery", e: "🔋", a: "pulse" }, { id: "alien", e: "👾", a: "bounce" }, { id: "ghost", e: "👻", a: "float" }] }
]
function find(pack, id) {
    for (var i = 0; i < packs.length; i++)
        if (packs[i].id === pack)
            for (var j = 0; j < packs[i].items.length; j++)
                if (packs[i].items[j].id === id) return packs[i].items[j]
    return { id: id, e: "✨", a: "pulse" }
}
