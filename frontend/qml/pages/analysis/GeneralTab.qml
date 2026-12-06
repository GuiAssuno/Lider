// Subguia "Geral": resumo geral + histórico recente REAL do time (clicável para abrir os detalhes).
import QtQuick
import QtQuick.Layouts
import Lider
import Lider.Core

ScrollPage {
    id: root
    margin: 0
    readonly property var summary: Matches.summary || ({})
    readonly property var recentMatches: summary.recentMatches || []
    readonly property int totalGames: Number(summary.totalMatches || 0)
    readonly property int totalWins: Number(summary.wins || 0)
    readonly property real overallWR: Number(summary.winRate || 0)

    RowLayout {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: 10
        Text {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            wrapMode: Text.WordWrap
            text: root.totalGames > 0
                  ? ("Partidas conjuntas (Normal, Solo/Duo e Flex · 2+ membros juntos) — "
                     + root.totalGames + " jogos · " + root.totalWins + "V / " + (root.totalGames - root.totalWins)
                     + "D (" + root.overallWR.toFixed(1) + "% WR)")
                  : "Somente partidas (Normal, Solo/Duo e Flex) com 2+ membros do time jogando juntos."
            color: Theme.textDim
            font.pixelSize: Theme.fontSm
        }
        NeonButton {
            compact: true
            text: Matches.syncing ? "Sincronizando…" : "Sincronizar"
            glyph: Icons.glyph("refresh")
            variant: "ghost"
            enabled: !Matches.syncing
            onClicked: Matches.syncNow()
        }
    }

    NeonCard {
        id: recentCard
        Layout.fillWidth: true
        readonly property bool hideDuration: width > 0 && width < 520
        title: "Partidas recentes"
        icon: Icons.glyph("analysis")
        headerExtras: NeonButton {
            compact: true
            text: recentCard.width > 0 && recentCard.width < 430 ? "Histórico →" : "Ver histórico completo →"
            variant: "ghost"
            onClicked: App.navigate("matches")
        }

        EmptyState {
            visible: root.recentMatches.length === 0 && !Matches.syncing
            Layout.fillWidth: true
            glyph: Icons.glyph("history")
            title: "Nenhuma partida sincronizada ainda"
            description: "Clique em “Sincronizar” para buscar as partidas conjuntas do seu time na Riot API."
            actionText: "Sincronizar agora"
            onActionClicked: Matches.syncNow()
        }

        // Cabeçalho da tabela de partidas recentes reais
        RowLayout {
            visible: root.recentMatches.length > 0
            Layout.fillWidth: true
            Layout.leftMargin: 8
            Layout.rightMargin: 8
            spacing: 8
            Text { Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 118; elide: Text.ElideRight; text: "DATA"; color: Theme.textMuted; font.pixelSize: Theme.fontXs; font.bold: true }
            Text { Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 145; elide: Text.ElideRight; text: "FILA"; color: Theme.textMuted; font.pixelSize: Theme.fontXs; font.bold: true }
            Text { Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 82;  elide: Text.ElideRight; text: "MEMBROS"; color: Theme.textMuted; font.pixelSize: Theme.fontXs; font.bold: true; horizontalAlignment: Text.AlignHCenter }
            Text { Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 82;  elide: Text.ElideRight; text: "RESULTADO"; color: Theme.textMuted; font.pixelSize: Theme.fontXs; font.bold: true }
            Text { visible: !recentCard.hideDuration; Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 68; elide: Text.ElideRight; text: "DURAÇÃO"; color: Theme.textMuted; font.pixelSize: Theme.fontXs; font.bold: true; horizontalAlignment: Text.AlignRight }
            Text { Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 96;  elide: Text.ElideRight; text: "K / D / A"; color: Theme.textMuted; font.pixelSize: Theme.fontXs; font.bold: true; horizontalAlignment: Text.AlignRight }
        }

        Repeater {
            model: root.recentMatches
            delegate: Rectangle {
                id: mrow
                required property int index
                required property var modelData
                Layout.fillWidth: true
                implicitHeight: 40
                radius: 8
                color: ma.containsMouse
                       ? Theme.alpha(Theme.accent, 0.16)
                       : (index % 2 === 0 ? Theme.alpha(Theme.bg, 0.45) : "transparent")

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 8
                    anchors.rightMargin: 8
                    spacing: 8
                    Text { Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 118; elide: Text.ElideRight; text: mrow.modelData.date || "—"; color: Theme.text; font.pixelSize: Theme.fontSm }
                    Text { Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 145; elide: Text.ElideRight; text: mrow.modelData.queue || "—"; color: Theme.textDim; font.pixelSize: Theme.fontSm }
                    Text { Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 82;  elide: Text.ElideRight; text: mrow.modelData.members || "—"; color: Theme.gold; font.pixelSize: Theme.fontSm; font.bold: true; horizontalAlignment: Text.AlignHCenter }
                    Text {
                        Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 82
                        elide: Text.ElideRight
                        text: mrow.modelData.result || "—"
                        color: mrow.modelData.win ? Theme.green : Theme.red
                        font.pixelSize: Theme.fontSm; font.bold: true
                    }
                    Text { visible: !recentCard.hideDuration; Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 68; elide: Text.ElideRight; text: mrow.modelData.duration || "—"; color: Theme.textDim; font.pixelSize: Theme.fontSm; horizontalAlignment: Text.AlignRight }
                    Text { Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.preferredWidth: 96;  elide: Text.ElideRight; text: mrow.modelData.score || "—"; color: Theme.text; font.pixelSize: Theme.fontSm; font.bold: true; horizontalAlignment: Text.AlignRight }
                }

                MouseArea {
                    id: ma
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        if (mrow.modelData.id) {
                            App.navigate("matches")
                            Matches.openMatch(mrow.modelData.id)
                        }
                    }
                }
            }
        }
    }
}
