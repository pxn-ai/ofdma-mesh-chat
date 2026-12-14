import QtQuick
import "../components"

SheetPage {
    id: page
    title: "Chats"
    property var st: Backend.stats()

    SectionTitle { text: "Typing" }
    SettingRow { text: "Enter sends"; sub: Prefs.enterSends ? "Shift+Enter makes a new line" : "Ctrl+Enter sends, Enter makes a new line"; Toggle { checked: Prefs.enterSends; onToggled: (on) => Prefs.enterSends = on } }
    SettingRow { text: "Let others see when I type"; Toggle { checked: Prefs.sendTyping; onToggled: (on) => Prefs.sendTyping = on } }
    SettingRow { text: "24-hour clock"; Toggle { checked: Prefs.clock24; onToggled: (on) => Prefs.clock24 = on } }
    SettingRow { text: "Link quality next to people"; Toggle { checked: Prefs.linkBadges; onToggled: (on) => Prefs.linkBadges = on } }

    SectionTitle { text: "Downloads" }
    SettingRow {
        text: "Load pictures and voice notes by themselves"
        sub: Prefs.autoDownloadMB <= 0 ? "Never: tap to load" : "Up to " + Number(Prefs.autoDownloadMB).toFixed(Prefs.autoDownloadMB < 1 ? 1 : 0) + " MB"
        SliderX { width: Style.px(130); from: 0; to: 16; stepSize: 0.5; value: Prefs.autoDownloadMB; onMoved: Prefs.autoDownloadMB = value }
    }
    Label2 { width: parent.width; wrapMode: Text.WordWrap; dim: true; size: 12; text: "Everything shares the radio, so large files take a while: about 0.5 to 6 Mb/s depending on the link." }

    SectionTitle { text: "Storage" }
    Card {
        Row { spacing: 24
            Column { Label2 { text: page.st.messages; size: 22; font.weight: Font.Bold } Label2 { text: "messages"; dim: true; size: 12 } }
            Column { Label2 { text: page.st.files; size: 22; font.weight: Font.Bold } Label2 { text: "of files"; dim: true; size: 12 } }
        }
        Label2 { width: parent.width; wrapMode: Text.WordWrap; dim: true; size: 12; text: "Saved files go to Downloads/OFDMA Chat." }
    }
}
