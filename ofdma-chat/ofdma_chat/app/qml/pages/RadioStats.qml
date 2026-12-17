import QtQuick
import "../components"

// Live radio stats of this station's receiver: the received band, SNR across it,
// and per station heard its constellation, EVM, per-subcarrier SNR, channel,
// MCS, throughput and block errors. From the local MAC only, 4 times a second.
SheetPage {
    id: page
    title: "Radio stats"
    property bool wideSheet: true
    readonly property var r: Backend.radio
    readonly property bool live: !!(r && r.live)
    property int focusStation: -1   // -1: every station; else only that one's card

    Component.onCompleted: { Backend.watchRadio(true); syncStations() }
    Component.onDestruction: Backend.watchRadio(false)

    function num(v, d) {
        if (v === undefined || v === null || v < -98) return "–"
        var t = Number(v).toFixed(d)
        return Number(t) === 0 ? Number(0).toFixed(d) : t   // no "-0"
    }
    function rate(k) { return k < 0 ? "–" : k >= 1000 ? (k / 1000).toFixed(2) + " Mb/s" : Math.round(k) + " kb/s" }
    function delay(us) { return us < 0 ? "measuring" : us >= 1000 ? (us / 1000).toFixed(2) + " ms" : us.toFixed(1) + " µs" }
    function stateText(s) {
        if (!s) return "no radio"
        return { "coordinator": "coordinator", "synced": "in sync", "locked": "in sync", "acquire": "looking for the network", "off": "radio off" }[s] || s
    }

    // ------------------------------------------------------------ this station
    Rectangle {
        width: parent.width
        height: head.implicitHeight + 2 * Style.sp(14)
        radius: Style.radius
        gradient: Gradient {
            GradientStop { position: 0.0; color: Qt.lighter(Theme.surface2, Theme.dark ? 1.18 : 1.0) }
            GradientStop { position: 1.0; color: Theme.surface2 }
        }
        border.color: Style.alpha(Theme.text, 0.06)
        Rectangle { anchors.bottom: parent.bottom; anchors.bottomMargin: -3; z: -1; width: parent.width; height: parent.height; radius: parent.radius; color: Style.alpha("#000000", Theme.dark ? 0.45 : 0.10) }
        Column {
            id: head
            x: Style.sp(14); y: Style.sp(14)
            width: parent.width - 2 * Style.sp(14)
            spacing: Style.sp(10)
            Row {
                spacing: 10
                Rectangle {
                    width: Style.px(10); height: width; radius: width / 2
                    anchors.verticalCenter: parent.verticalCenter
                    color: page.live ? Theme.online : Theme.danger
                    SequentialAnimation on opacity { running: page.live && Style.lively; loops: Animation.Infinite
                        NumberAnimation { to: 0.35; duration: 700 } NumberAnimation { to: 1; duration: 700 } }
                }
                Label2 {
                    text: page.live ? "Live · station " + page.r.station + " · " + page.stateText(page.r.state)
                                    : (Backend.network.connected ? "Waiting for radio stats from the MAC…" : "No radio connected")
                    font.weight: Font.DemiBold; size: 14
                }
            }
            Grid {
                visible: page.live
                width: parent.width
                columns: 4
                columnSpacing: Style.sp(8); rowSpacing: Style.sp(8)
                Repeater {
                    model: [
                        { k: "Coordinator", v: page.r.coordinator >= 0 ? "Station " + page.r.coordinator : "–" },
                        { k: "Duplex", v: page.r.halfDuplex ? "Half" : "Full" },
                        { k: "Frequency offset", v: page.num((page.r.cfoHz || 0) / 1000, 2) + " kHz" },
                        { k: "Loop delay", v: page.delay(page.r.loopDelayUs === undefined ? -1 : page.r.loopDelayUs) },
                    ]
                    Column {
                        width: (head.width - 3 * Style.sp(8)) / 4
                        Label2 { text: modelData.k; size: 11; dim: true; width: parent.width }
                        Label2 { text: modelData.v; size: 14; font.weight: Font.DemiBold; width: parent.width }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------ the band
    SectionTitle { text: "Received band" }
    Card {
        Scope {
            width: parent.width
            height: Style.px(190)
            SpectrumPlot { anchors.fill: parent; anchors.margins: 6; psd: page.r.psd || []; bands: page.r.bands || [] }
            Label2 { visible: !page.live; anchors.centerIn: parent; text: "No spectrum yet"; dim: true; size: 12 }
        }
        Label2 {
            width: parent.width; wrapMode: Text.WordWrap; dim: true; size: 11.5
            text: "Power per 15 kHz bin in dBFS, averaged over the last quarter second. Each station sends on its own 12-subcarrier sub-band; your own band is loud because your transmitter leaks into your receiver."
        }
    }

    SectionTitle { text: "SNR per subcarrier" }
    Card {
        Scope {
            width: parent.width
            height: Style.px(120)
            BandSnr { anchors.fill: parent; anchors.margins: 6; bands: page.r.bands || [] }
        }
    }

    // ------------------------------------------------------------ every station heard
    SectionTitle { text: "Stations heard" }
    // The cards are keyed by station, so a new report updates them in place: a fresh
    // array as the model would rebuild every card (and its plots) 4 times a second.
    property var shownStations: []
    function peerOf(st) {
        var ps = page.r.peers || []
        for (var i = 0; i < ps.length; i++)
            if (ps[i].station === st) return ps[i]
        return null
    }
    function syncStations() {
        var ids = (page.r.peers || []).map(function (p) { return p.station })
                                      .filter(function (s) { return page.focusStation < 0 || s === page.focusStation })
        if (ids.join(",") !== page.shownStations.join(","))
            page.shownStations = ids
    }
    onRChanged: syncStations()
    onFocusStationChanged: syncStations()
    Repeater {
        model: page.shownStations
        Card {
            id: card
            readonly property var p: page.peerOf(modelData) || ({ station: modelData, name: "", color: 0, heard: false, mod: "", frames: 0, history: [], points: [], levels: [], scSnr: [], chan: [], sinr: -100, evmPct: -1, evmDb: -100, mcsIn: -1, mcsOut: -1, rxKbps: -1, txKbps: -1, bler: -1, cfoRes: -100, tau: -100 })
            readonly property color tint: Style.c1(p.color)
            readonly property real sq: Math.min(Style.px(210), card.width * 0.42)
            Row {
                width: parent.width
                spacing: 12
                Avatar { size: Style.px(40); initials: card.p.name.split(" ").map(function (x) { return x[0] }).join("").substring(0, 2).toUpperCase(); colorIndex: card.p.color; online: card.p.heard; showOnline: true; dotBorder: Theme.surface2 }
                Column {
                    width: parent.width - Style.px(40) - 12 - bars.width - 12
                    anchors.verticalCenter: parent.verticalCenter
                    Label2 { width: parent.width; text: card.p.name + "  ·  station " + card.p.station; font.weight: Font.DemiBold }
                    Label2 { width: parent.width; text: card.p.heard ? card.p.mod + " · " + card.p.frames + " frames in the last ¼ s" : "not heard in the last quarter second"; dim: true; size: 12.5 }
                }
                SignalBars { id: bars; size: Style.px(22); quality: card.p.heard ? Style.sinrQuality(card.p.sinr) : 0; anchors.verticalCenter: parent.verticalCenter }
            }
            Row {
                width: parent.width
                spacing: Style.sp(12)
                Scope {
                    width: card.sq; height: card.sq
                    Constellation {
                        anchors.fill: parent; anchors.margins: 4
                        points: card.p.points || []; levels: card.p.levels || []; color: card.tint; live: card.p.heard
                    }
                    Label2 { anchors.left: parent.left; anchors.top: parent.top; anchors.margins: 7; text: "I/Q"; size: 10; dim: true }
                    Label2 { anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 7; text: (card.p.points || []).length / 2 + " points"; size: 10; dim: true }
                }
                Grid {
                    width: parent.width - card.sq - Style.sp(12)
                    columns: 2
                    columnSpacing: Style.sp(8); rowSpacing: Style.sp(8)
                    Repeater {
                        model: [
                            { k: "SINR", v: page.num(card.p.sinr, 1) + " dB", big: true },
                            { k: "EVM", v: card.p.evmPct < 0 ? "–" : page.num(card.p.evmPct, 1) + " %", sub: card.p.evmPct < 0 ? "" : page.num(card.p.evmDb, 1) + " dB", big: true },
                            { k: "MCS in / out", v: (card.p.mcsIn < 0 ? "–" : card.p.mcsIn) + " / " + (card.p.mcsOut < 0 ? "–" : card.p.mcsOut) },
                            { k: "Block errors", v: card.p.bler < 0 ? "–" : page.num(card.p.bler, 1) + " %" },
                            { k: "Data in", v: page.rate(card.p.rxKbps) },
                            { k: "Data out", v: page.rate(card.p.txKbps) },
                            { k: "Freq. error left", v: page.num(card.p.cfoRes, 0) + " Hz" },
                            { k: "Timing", v: page.num(card.p.tau, 1) + " samples" },
                        ]
                        Rectangle {
                            width: (parent.width - Style.sp(8)) / 2
                            height: tileCol.implicitHeight + Style.sp(12)
                            radius: Style.radius - 6
                            color: modelData.big ? Style.alpha(card.tint, 0.14) : Style.alpha(Theme.text, 0.04)
                            border.color: modelData.big ? Style.alpha(card.tint, 0.35) : "transparent"
                            Column {
                                id: tileCol
                                x: Style.sp(8); y: Style.sp(6)
                                width: parent.width - 2 * Style.sp(8)
                                Label2 { text: modelData.k; size: 10.5; dim: true; width: parent.width }
                                Row {
                                    spacing: 5
                                    Label2 { text: modelData.v; size: modelData.big ? 17 : 13; font.weight: Font.DemiBold }
                                    Label2 { visible: !!modelData.sub; text: modelData.sub || ""; size: 11; dim: true; anchors.baseline: parent.children[0].baseline }
                                }
                            }
                        }
                    }
                }
            }
            Label2 { text: "SNR per subcarrier (bars) and channel gain (line)"; size: 11; dim: true }
            Scope {
                width: parent.width
                height: Style.px(92)
                ChannelBars { anchors.fill: parent; anchors.margins: 4; snr: card.p.scSnr || []; chan: card.p.chan || []; color: card.tint }
            }
            Label2 { text: "SINR, last 30 s"; size: 11; dim: true }
            Sparkline {
                width: parent.width
                height: Style.px(40)
                lo: -5; hi: 40
                values: card.p.history || []
                color: Style.qualityColor(Style.sinrQuality(card.p.sinr))
            }
        }
    }
    Label2 {
        visible: !(page.r.peers && page.r.peers.length)
        width: parent.width; wrapMode: Text.WordWrap; dim: true
        text: page.live ? "No other station heard yet." : "The stats come from this computer's station (its MAC passes them on locally; nothing extra goes over the air)."
    }
}
