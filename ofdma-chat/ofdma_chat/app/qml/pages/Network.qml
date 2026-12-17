import QtQuick
import "../components"

SheetPage {
    id: page
    title: "Network"
    readonly property var n: Backend.network
    property int tick: 0
    Timer { interval: 1000; running: true; repeat: true; onTriggered: page.tick++ }

    Rectangle {
        width: parent.width
        height: Style.px(330)
        radius: Style.radius + 2
        color: Theme.surface2
        clip: true
        MeshGraph { anchors.fill: parent; anchors.margins: 4 }
        Label2 {
            anchors.left: parent.left; anchors.top: parent.top; anchors.margins: 12
            text: page.n.connected ? (page.n.halfDuplex ? "Half duplex" : "Full duplex") + (page.n.demo ? " · demo" : "") : "No radio"
            size: 12; color: Theme.accent; font.weight: Font.DemiBold
        }
        Label2 {
            anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 12
            text: page.n.coordinator >= 0 ? "👑 coordinator: station " + page.n.coordinator : ""
            size: 12; dim: true
        }
    }

    SettingRow {
        width: parent.width
        icon: "wave"; tint: "#06b6d4"
        text: "Radio stats"
        sub: "Constellation, spectrum, EVM and SNR per subcarrier, live"
        chevron: true
        onClicked: page.sheet.push(Qt.resolvedUrl("RadioStats.qml"))
    }

    SectionTitle { text: "Duplex" }
    Segmented {
        id: mode
        width: parent.width
        options: ["Automatic", "Full duplex", "Half duplex"]
        current: Math.max(0, ["auto", "off", "on"].indexOf(page.n.mode || "auto"))
        onPicked: (i) => Backend.setHalfDuplex(["auto", "off", "on"][i])
    }
    Label2 {
        width: parent.width; wrapMode: Text.WordWrap; dim: true; size: 12
        text: "Full duplex lets every station talk at once on its own sub-band. When a link is too weak for that (your own transmission drowns the others), the stations take turns. Automatic measures and picks the faster one."
    }

    SectionTitle { text: "Links" }
    Repeater {
        model: page.n.peers || []
        Card {
            id: linkCard
            MouseArea {   // a tap opens this station's radio stats
                parent: linkCard; anchors.fill: parent; z: -1
                cursorShape: Qt.PointingHandCursor
                onClicked: page.sheet.push(Qt.resolvedUrl("RadioStats.qml"), { focusStation: modelData.station })
            }
            Row {
                width: parent.width
                spacing: 12
                Avatar { size: Style.px(40); initials: modelData.name.split(" ").map(function (x) { return x[0] }).join("").substring(0, 2).toUpperCase(); colorIndex: modelData.color; online: modelData.up; showOnline: true; dotBorder: Theme.surface2 }
                Column {
                    width: parent.width - Style.px(40) - 12 - bars.width - 12
                    anchors.verticalCenter: parent.verticalCenter
                    Label2 { width: parent.width; text: modelData.name + "  ·  station " + modelData.station; font.weight: Font.DemiBold }
                    Label2 { width: parent.width; text: modelData.up ? (modelData.mcsText || "measuring…") + " · " + Math.round(modelData.sinr) + " dB SINR" : "out of range"; dim: true; size: 12.5 }
                }
                SignalBars { id: bars; size: Style.px(22); quality: modelData.up ? Style.sinrQuality(modelData.sinr) : 0; anchors.verticalCenter: parent.verticalCenter }
            }
            Sparkline {
                width: parent.width
                height: Style.px(46)
                values: { page.tick; return Backend.linkHistory(modelData.station) }
                color: Style.qualityColor(Style.sinrQuality(modelData.sinr))
            }
        }
    }
    Label2 { visible: !(page.n.peers && page.n.peers.length); text: "No other stations heard yet."; dim: true }

    SectionTitle { text: "Radio" }
    Card {
        Label2 { text: "Station " + page.n.station + " · PHY " + (page.n.state || "?"); size: 13 }
        Label2 { text: "Queued at the MAC: " + Backend.stats().queued; size: 12.5; dim: true }
        Label2 { width: parent.width; wrapMode: Text.WordWrap; text: "2.45 GHz, 1.92 MS/s OFDM, one 12-subcarrier sub-band per station. QPSK to 256-QAM with 5G NR LDPC, chosen per link."; size: 12; dim: true }
    }
}
