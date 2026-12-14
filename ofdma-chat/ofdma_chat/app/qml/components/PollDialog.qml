import QtQuick
import QtQuick.Controls.Basic

// Create a poll: question, 2..10 options, one or many answers.
Modal {
    id: root
    title: "New poll"
    property var options: ["", ""]
    signal create(string question, var options, bool multi)
    onOpened: { q.text = ""; options = ["", ""]; multi.checked = false; q.forceActiveFocus() }
    Field { id: q; width: parent.width; placeholderText: "Ask a question"; icon: "poll" }
    Label2 { text: "Options"; size: 12; dim: true }
    Repeater {
        model: root.options.length
        Row {
            spacing: 6
            Field {
                width: root.width - 40 - 40
                placeholderText: "Option " + (index + 1)
                text: root.options[index]
                onTextChanged: { var o = root.options; o[index] = text }
                onAccepted: if (index === root.options.length - 1 && root.options.length < 10) { var o = root.options.slice(); o.push(""); root.options = o }
            }
            IconButton {
                anchors.verticalCenter: parent.verticalCenter
                icon: "close"; size: 34
                enabled2: root.options.length > 2
                onClicked: { var o = root.options.slice(); o.splice(index, 1); root.options = o }
            }
        }
    }
    AppButton {
        visible: root.options.length < 10
        kind: "ghost"; icon: "plus"; text: "Add option"
        onClicked: { var o = root.options.slice(); o.push(""); root.options = o }
    }
    Row {
        spacing: 12
        Toggle { id: multi }
        Label2 { text: "People can pick more than one"; anchors.verticalCenter: parent.verticalCenter }
    }
    footer: [
        AppButton { kind: "secondary"; text: "Cancel"; onClicked: root.close() },
        AppButton {
            text: "Create poll"; icon: "poll"
            enabled2: q.text.trim() !== "" && root.options.filter(function (o) { return o.trim() !== "" }).length >= 2
            onClicked: { root.create(q.text, root.options.filter(function (o) { return o.trim() !== "" }), multi.checked); root.close() }
        }
    ]
}
