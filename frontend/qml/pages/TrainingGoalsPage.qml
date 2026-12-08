// Treino > Metas e Evolução (RF-T03, RNF-T01/T02): metas reais por atleta e evolução vs. referência da rota.
import QtQuick
import QtQuick.Layouts
import Lider
import Lider.Core

Item {
    id: root
    readonly property var athletes: Training.data.athletes || []
    readonly property var prof: (Training.data.selectedAthlete && Training.data.selectedAthlete.profile) || ({})
    Component.onCompleted: Training.ensureLoaded()
    LoadingBar { anchors { top: parent.top; left: parent.left; right: parent.right } running: Training.loading || Training.syncing }

    ScrollPage {
        anchors.fill: parent
        PageHeader {
            title: "Metas e Evolução"
            subtitle: "Metas calculadas a partir do histórico real (Solo + Equipe) de todas as contas do atleta."
            NeonButton {
                compact: true
                text: "Atualizar"
                glyph: Icons.glyph("refresh")
                variant: "ghost"
                onClicked: Training.reload()
            }
        }

        // Seletor rápido de atleta
        Flow {
            visible: root.athletes.length > 0
            Layout.fillWidth: true
            spacing: 8

            Repeater {
                model: root.athletes
                delegate: Rectangle {
                    id: gPill
                    required property var modelData
                    readonly property bool sel: modelData.id === Training.selectedPlayerId
                    implicitWidth: gRow.implicitWidth + 20
                    implicitHeight: 36
                    radius: 18
                    color: sel ? Theme.alpha(Theme.accent, 0.25) : Theme.alpha(Theme.bg, 0.55)
                    border.width: sel ? 2 : 1
                    border.color: sel ? Theme.accent : Theme.border

                    RowLayout {
                        id: gRow
                        anchors.centerIn: parent
                        spacing: 7
                        Avatar { size: 22; text: gPill.modelData.nick || "?"; source: gPill.modelData.iconUrl || ""; ring: gPill.sel ? Theme.gold : Theme.accent }
                        Text { text: (gPill.modelData.nick || "?") + " · " + (gPill.modelData.role || ""); color: Theme.text; font.pixelSize: Theme.fontSm; font.bold: gPill.sel }
                    }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: Training.selectPlayer(gPill.modelData.id) }
                }
            }
        }

        NeonCard {
            Layout.fillWidth: true
            title: "Metas de treino" + (root.prof.nick ? (" — " + root.prof.nick) : "")
            icon: Icons.glyph("goals")
            accent: Theme.gold

            Text {
                visible: (Training.data.goals || []).length === 0
                text: "Sincronize partidas deste atleta na aba Diagnóstico para gerar metas personalizadas."
                color: Theme.textMuted
                font.pixelSize: Theme.fontSm
            }

            Repeater {
                model: Training.data.goals || []
                delegate: RowLayout {
                    id: gr
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 14
                    Rectangle {
                        width: 24; height: 24; radius: 6
                        color: gr.modelData.done ? Theme.green : "transparent"
                        border.width: 2; border.color: gr.modelData.done ? Theme.green : Theme.textMuted
                        Text { anchors.centerIn: parent; visible: gr.modelData.done; text: "✔"; color: Theme.bg; font.pixelSize: 15; font.bold: true }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: Training.toggleGoal(gr.modelData.id) }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 4
                        RowLayout {
                            Text { text: gr.modelData.title; color: gr.modelData.done ? Theme.textMuted : Theme.text; font.pixelSize: Theme.fontMd; font.strikeout: gr.modelData.done }
                            Rectangle {
                                implicitWidth: sc.implicitWidth + 14; implicitHeight: 20; radius: 10
                                color: Theme.alpha(Theme.accent, 0.2)
                                Text { id: sc; anchors.centerIn: parent; text: gr.modelData.scope; color: Theme.textDim; font.pixelSize: Theme.fontXs }
                            }
                        }
                        BarRow {
                            label: ""; labelWidth: 0
                            value: Number(gr.modelData.current || 0); maxValue: Math.max(1, Number(gr.modelData.target || 1))
                            valueText: gr.modelData.current + " / " + gr.modelData.target + " " + gr.modelData.unit
                            barColor: gr.modelData.done ? Theme.green : Theme.accent
                        }
                    }
                }
            }
        }

        GridLayout {
            Layout.fillWidth: true
            columns: root.width > 900 ? 2 : 1
            columnSpacing: 14; rowSpacing: 14
            Repeater {
                model: Training.data.evolution || []
                delegate: NeonCard {
                    id: ec
                    required property var modelData
                    readonly property var pts: modelData.points || [0, 0]
                    readonly property real last: pts.length > 0 ? Number(pts[pts.length - 1]) : 0
                    readonly property bool lowerBetter: Boolean(modelData.lowerBetter) || modelData.key === "throw" || modelData.key === "deaths"
                    readonly property bool good: lowerBetter ? last <= Number(modelData.benchmark || 0) : last >= Number(modelData.benchmark || 0)
                    Layout.fillWidth: true
                    title: modelData.label; icon: Icons.glyph("up"); accent: good ? Theme.green : Theme.gold
                    RowLayout {
                        Layout.fillWidth: true
                        Text { text: ec.last + (ec.modelData.unit || ""); color: Theme.text; font.pixelSize: Theme.fontHuge; font.bold: true }
                        Item { Layout.fillWidth: true }
                        ColumnLayout {
                            Text { text: "Referência da rota"; color: Theme.textMuted; font.pixelSize: Theme.fontXs }
                            Text { text: ec.modelData.benchmark + (ec.modelData.unit || ""); color: ec.good ? Theme.green : Theme.gold; font.pixelSize: Theme.fontLg; font.bold: true }
                        }
                    }
                    Sparkline { Layout.fillWidth: true; Layout.preferredHeight: 70; values: ec.pts; lineColor: ec.good ? Theme.green : Theme.gold }
                }
            }
        }
    }
}
