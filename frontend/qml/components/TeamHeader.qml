// Cabeçalho fixo do time ativo: logo, nome, abreviação e botão atualizar (RF-A01), totalmente responsivo.
import QtQuick
import QtQuick.Layouts
import Lider
import Lider.Core

Rectangle {
    id: root
    property string subtitle: "Análise completa da sua equipe"
    property string updatedAt: ""
    property bool showRefresh: true
    signal refresh()

    readonly property bool compact: width > 0 && width < 600

    Layout.fillWidth: true
    Layout.minimumWidth: 0
    implicitHeight: compact ? 78 : 88
    radius: Theme.radius
    clip: true
    border.width: 1
    border.color: Theme.alpha(Theme.borderHi, 0.6)
    gradient: Gradient {
        orientation: Gradient.Horizontal
        GradientStop { position: 0.0; color: Theme.surfaceHi }
        GradientStop { position: 1.0; color: Theme.surface }
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: root.compact ? 12 : 16
        spacing: root.compact ? 10 : 14

        Avatar {
            size: root.compact ? 46 : 56
            text: App.activeTeam.tag || "?"
            source: App.activeTeam.logoPath || ""
        }

        ColumnLayout {
            id: titleCol
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 2

            Row {
                id: nameRow
                Layout.fillWidth: true
                height: Math.max(nameTxt.implicitHeight, 22)
                spacing: 8

                Text {
                    id: nameTxt
                    width: Math.min(implicitWidth, Math.max(40, nameRow.width - (tagPill.visible ? tagPill.width + 8 : 0)))
                    anchors.verticalCenter: parent.verticalCenter
                    elide: Text.ElideRight
                    text: App.activeTeam.name || "—"
                    color: Theme.text
                    font.pixelSize: root.compact ? Theme.fontLg : Theme.fontXl
                    font.bold: true
                }
                Rectangle {
                    id: tagPill
                    anchors.verticalCenter: parent.verticalCenter
                    visible: (App.activeTeam.tag || "") !== ""
                    width: tagTxt.implicitWidth + 14
                    height: 20
                    radius: 10
                    color: Theme.alpha(Theme.accent, 0.25)
                    border.width: 1
                    border.color: Theme.accent
                    Text {
                        id: tagTxt
                        anchors.centerIn: parent
                        text: App.activeTeam.tag || ""
                        color: Theme.textDim
                        font.pixelSize: Theme.fontXs
                        font.bold: true
                    }
                }
            }

            Text {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                elide: Text.ElideRight
                text: (root.compact && root.updatedAt !== "")
                      ? ("Atualizado: " + root.updatedAt)
                      : root.subtitle
                color: Theme.textDim
                font.pixelSize: root.compact ? Theme.fontSm : Theme.fontMd
            }
        }

        ColumnLayout {
            visible: root.updatedAt !== "" && !root.compact
            spacing: 0
            Text { text: "Última atualização"; color: Theme.textMuted; font.pixelSize: Theme.fontXs; horizontalAlignment: Text.AlignRight; Layout.alignment: Qt.AlignRight }
            Text { text: root.updatedAt; color: Theme.textDim; font.pixelSize: Theme.fontSm; horizontalAlignment: Text.AlignRight; Layout.alignment: Qt.AlignRight }
        }

        NeonButton {
            visible: root.showRefresh
            compact: true
            Layout.alignment: Qt.AlignVCenter
            text: root.width > 0 && root.width < 390 ? "" : "Atualizar"
            glyph: Icons.glyph("refresh")
            onClicked: root.refresh()
        }
    }
}
