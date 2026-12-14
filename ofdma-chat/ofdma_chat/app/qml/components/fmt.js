.pragma library
// Message text -> rich text: links, @mentions, *bold*, _italic_, ~strike~, `code`.

function esc(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;")
}

function rich(text, linkColor, mentionColor, codeBg, mono) {
    var parts = String(text).split("`")
    var out = []
    for (var i = 0; i < parts.length; i++) {
        var p = parts[i]
        if (i % 2 === 1 && i < parts.length - 1) {
            out.push('<span style="font-family:' + mono + '; background-color:' + codeBg + ';">&#8239;' + esc(p) + '&#8239;</span>')
            continue
        }
        if (i % 2 === 1) p = "`" + p   // unmatched backtick
        var s = esc(p)
        s = s.replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>")
        s = s.replace(/(^|[\s(>])\*([^*\n]+)\*(?=$|[\s.,!?:;)<])/g, "$1<b>$2</b>")
        s = s.replace(/(^|[\s(>])_([^_\n]+)_(?=$|[\s.,!?:;)<])/g, "$1<i>$2</i>")
        s = s.replace(/(^|[\s(>])~([^~\n]+)~(?=$|[\s.,!?:;)<])/g, "$1<s>$2</s>")
        s = s.replace(/(https?:\/\/[^\s<]+[^\s<.,!?:;)])/g, '<a href="$1" style="color:' + linkColor + '; text-decoration:underline;">$1</a>')
        s = s.replace(/(^|[\s(>])@([A-Za-z0-9_À-ɏͰ-῿]+)/g, '$1<span style="color:' + mentionColor + '; font-weight:600;">@$2</span>')
        out.push(s)
    }
    return out.join("").replace(/\n/g, "<br>")
}

function plainLen(text) { return String(text).length }

function initials(name) {
    var parts = String(name).split(" ").filter(function (x) { return x.length > 0 })
    if (parts.length === 0) return "?"
    if (parts.length === 1) return parts[0].substring(0, 2).toUpperCase()
    return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}
