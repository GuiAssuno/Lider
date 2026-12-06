// Visualizador de logs do launcher (erros QML, HTTP e avisos).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Lider
import Lider.Core

NeonPopup {
    id: root
    title: "Logs do Launcher"
    dialogWidth: 760
    property bool onlyErrors: false

    readonly property var filteredEntries: {
        var list = Logs.entries || []
        if (!root.onlyErrors) return list
        var out = []
        for (var i = 0; i < list.length; i++) {
            var lv = list[i].level
            if (lv === "warn" || lv === "error") out.push(list[i])
        }
        return out
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 10
        NeonTabBar {
            model: ["Todos (" + Logs.entries.length + ")", "Erros/Avisos (" + Logs.errorCount + ")"]
            currentIndex: root.onlyErrors ? 1 : 0
            onActivated: i => root.onlyErrors = (i === 1)
        }
        Item { Layout.fillWidth: true }
        NeonButton { text: "Abrir pasta"; variant: "ghost"; onClicked: Logs.openLogFolder() }
        NeonButton {
            text: "Copiar"
            variant: "ghost"
            onClicked: { Logs.copyAll(); App.notify("Logs copiados para a área de transferência.") }
        }
        NeonButton { text: "Limpar"; variant: "ghost"; onClicked: Logs.clear() }
    }

    Text {
        Layout.fillWidth: true
        elide: Text.ElideMiddle
        text: "Arquivo persistente (inclui crashes): " + Logs.logFilePath
        color: Theme.textMuted
        font.pixelSize: Theme.fontXs
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 360
        radius: 10
        color: Theme.alpha(Theme.bg, 0.85)
        border.width: 1
        border.color: Theme.border

        ListView {
            id: logList
            anchors.fill: parent
            anchors.margins: 8
            clip: true
            spacing: 4
            model: root.filteredEntries
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            onCountChanged: Qt.callLater(() => logList.positionViewAtEnd())

            delegate: Rectangle {
                required property var modelData
                width: logList.width - 8
                implicitHeight: row.implicitHeight + 8
                radius: 6
                color: modelData.level === "error" ? Theme.alpha(Theme.red, 0.14)
                       : (modelData.level === "warn" ? Theme.alpha(Theme.gold, 0.12) : "transparent")

                RowLayout {
                    id: row
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 6 }
                    spacing: 8
                    Text {
                        text: modelData.time
                        color: Theme.textMuted
                        font.pixelSize: Theme.fontXs
                        font.family: "Consolas"
                    }
                    Text {
                        text: modelData.level.toUpperCase()
                        color: modelData.level === "error" ? Theme.red
                               : (modelData.level === "warn" ? Theme.gold : Theme.blue)
                        font.pixelSize: Theme.fontXs
                        font.bold: true
                        font.family: "Consolas"
                        Layout.preferredWidth: 44
                    }
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WrapAnywhere
                        text: "[" + modelData.category + "] " + modelData.message
                        color: Theme.text
                        font.pixelSize: Theme.fontSm
                        font.family: "Consolas"
                    }
                }
            }
        }

        Text {
            anchors.centerIn: parent
            visible: root.filteredEntries.length === 0
            text: root.onlyErrors ? "Nenhum erro ou aviso registrado." : "Nenhum registro ainda."
            color: Theme.textMuted
            font.pixelSize: Theme.fontMd
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Item { Layout.fillWidth: true }
        NeonButton { text: "Fechar"; onClicked: root.close() }
    }
}
