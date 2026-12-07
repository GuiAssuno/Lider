// Histórico de Partidas da Equipe: Normal, Solo/Duo e Flex apenas com 2+ membros jogando juntos.
// Ordenado por data DESC, sem repetição, paginado de 20 em 20 com rolagem infinita.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Lider
import Lider.Core

Item {
    id: root
    Component.onCompleted: Matches.ensureLoaded()

    LoadingBar {
        anchors { top: parent.top; left: parent.left; right: parent.right }
        running: Matches.loading || Matches.syncing || Matches.loadingMore
        z: 5
    }

    // Tela de detalhe quando uma partida é clicada
    Loader {
        anchors.fill: parent
        active: Matches.detailOpen
        visible: active
        source: "MatchDetailView.qml"
    }

    // Lista paginada de partidas conjuntas
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.width < 980 ? 14 : 24
        spacing: 14
        visible: !Matches.detailOpen

        TeamHeader {
            subtitle: "Partidas conjuntas (Normal, Solo/Duo e Flex · 2+ membros juntos · máx. 20 por página)"
            updatedAt: Matches.total > 0 ? (Matches.matches.length + " de " + Matches.total + " partidas") : ""
            showRefresh: false
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 10
            Text {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                elide: Text.ElideRight
                text: Matches.syncStatus !== ""
                      ? Matches.syncStatus
                      : (Matches.syncing
                         ? "Sincronizando histórico dos membros na Riot API…"
                         : ("Exibindo " + Matches.matches.length + " de " + Matches.total + " partidas conjuntas salvas"))
                color: Matches.collectingSeason ? Theme.gold : Theme.textDim
                font.pixelSize: Theme.fontSm
            }
            NeonComboBox {
                implicitWidth: root.width < 920 ? 150 : 185
                implicitHeight: 34
                font.pixelSize: Theme.fontSm
                model: Analysis.seasonOptions
                currentIndex: Analysis.seasonIndex
                onActivated: idx => Analysis.selectSeasonIndex(idx)
            }
            NeonButton {
                compact: true
                variant: Matches.collectingSeason ? "danger" : "ghost"
                text: Matches.collectingSeason ? "Pausar coleta" : "Coletar Temporada"
                glyph: Icons.glyph("refresh")
                onClicked: {
                    if (Matches.collectingSeason)
                        Matches.stopSeasonCollection()
                    else
                        Matches.startSeasonCollection()
                }
            }
            NeonButton {
                compact: true
                text: Matches.syncing ? "Sincronizando…" : "Sincronizar Riot"
                glyph: Icons.glyph("refresh")
                enabled: !Matches.syncing
                onClicked: Matches.syncNow()
            }
        }

        Text {
            visible: Matches.error !== ""
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            text: Matches.error
            color: Theme.red
            font.pixelSize: Theme.fontSm
        }

        EmptyState {
            visible: !Matches.loading && !Matches.syncing && Matches.matches.length === 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            glyph: Icons.glyph("analysis")
            title: "Nenhuma partida conjunta encontrada ainda"
            description: "Clique em “Sincronizar Riot” para buscar partidas Normal, Solo/Duo e Flex em que 2 ou mais membros do time jogaram juntos."
            actionText: "Sincronizar agora"
            onActionClicked: Matches.syncNow()
        }

        ListView {
            id: matchList
            visible: Matches.matches.length > 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: 10
            model: Matches.matches
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            // Rolagem infinita: ao chegar perto do final, busca mais 20 partidas
            onContentYChanged: {
                if (!Matches.hasMore || Matches.loadingMore) return
                if (contentHeight > height && (contentY + height >= contentHeight - 160)) {
                    Matches.loadMore()
                }
            }

            delegate: Item {
                id: mcard
                required property var modelData
                width: matchList.width - 12
                implicitHeight: cardBox.implicitHeight

                NeonCard {
                    id: cardBox
                    width: parent.width
                    accent: cardMa.containsMouse ? Theme.accent : (mcard.modelData.win ? Theme.green : Theme.red)

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: matchList.width < 760 ? 10 : 16

                        // Resultado + Fila + Data + Duração
                        ColumnLayout {
                            Layout.preferredWidth: matchList.width < 760 ? 170 : 215
                            Layout.minimumWidth: 135
                            spacing: 3
                            RowLayout {
                                spacing: 8
                                Rectangle {
                                    implicitWidth: winLbl.implicitWidth + 14; implicitHeight: 22; radius: 11
                                    color: mcard.modelData.win ? Theme.alpha(Theme.green, 0.2) : Theme.alpha(Theme.red, 0.2)
                                    border.width: 1; border.color: mcard.modelData.win ? Theme.green : Theme.red
                                    Text {
                                        id: winLbl; anchors.centerIn: parent
                                        text: mcard.modelData.win ? "VITÓRIA" : "DERROTA"
                                        color: mcard.modelData.win ? Theme.green : Theme.red
                                        font.pixelSize: Theme.fontXs; font.bold: true
                                    }
                                }
                                Text {
                                    text: mcard.modelData.duration || ""
                                    color: Theme.textDim; font.pixelSize: Theme.fontSm; font.bold: true
                                }
                            }
                            Text {
                                Layout.fillWidth: true; elide: Text.ElideRight
                                text: mcard.modelData.queueName || "Partida"
                                color: Theme.text; font.pixelSize: Theme.fontMd; font.bold: true
                            }
                            Text {
                                Layout.fillWidth: true; elide: Text.ElideRight
                                text: mcard.modelData.date || ""
                                color: Theme.textMuted; font.pixelSize: Theme.fontXs
                            }
                        }

                        // Placar coletivo + quantos jogaram juntos
                        ColumnLayout {
                            Layout.preferredWidth: matchList.width < 760 ? 115 : 140
                            Layout.minimumWidth: 96
                            spacing: 2
                            Text {
                                Layout.fillWidth: true; elide: Text.ElideRight
                                text: (mcard.modelData.allyKills || 0) + " / " + (mcard.modelData.allyDeaths || 0) + " / " + (mcard.modelData.allyAssists || 0)
                                color: Theme.text; font.pixelSize: matchList.width < 760 ? Theme.fontMd : Theme.fontLg; font.bold: true
                            }
                            Text {
                                Layout.fillWidth: true; elide: Text.ElideRight
                                text: mcard.modelData.togetherCount + " membros juntos"
                                color: Theme.gold; font.pixelSize: Theme.fontXs; font.bold: true
                            }
                        }

                        // Membros do time que participaram da partida
                        Flow {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 120
                            spacing: 8
                            Repeater {
                                model: mcard.modelData.teamMembers || []
                                delegate: Rectangle {
                                    required property var modelData
                                    implicitWidth: tmRow.implicitWidth + 12
                                    implicitHeight: 40
                                    radius: 9
                                    color: Theme.alpha(Theme.bg, 0.6)
                                    border.width: 1
                                    border.color: Theme.border
                                    RowLayout {
                                        id: tmRow; anchors.centerIn: parent; spacing: 7
                                        ChampionIcon {
                                            size: 28
                                            source: modelData.championIcon || ""
                                            championId: (modelData.championKey || "").toLowerCase()
                                            name: modelData.championName || "?"
                                        }
                                        ColumnLayout {
                                            spacing: 0
                                            Text { text: modelData.nick || "?"; color: Theme.text; font.pixelSize: Theme.fontSm; font.bold: true }
                                            Text {
                                                text: (modelData.kills || 0) + "/" + (modelData.deaths || 0) + "/" + (modelData.assists || 0)
                                                color: Theme.textDim; font.pixelSize: Theme.fontXs
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        Text {
                            text: matchList.width < 760 ? "→" : "Ver detalhes →"
                            color: Theme.accent
                            font.pixelSize: Theme.fontSm
                            font.bold: true
                        }
                    }
                }

                MouseArea {
                    id: cardMa
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: Matches.openMatch(mcard.modelData.id)
                }
            }

            footer: Item {
                width: matchList.width
                height: Matches.hasMore ? 56 : 16
                NeonButton {
                    anchors.centerIn: parent
                    visible: Matches.hasMore
                    variant: "ghost"
                    text: Matches.loadingMore ? "Carregando mais partidas…" : "Carregar mais partidas"
                    enabled: !Matches.loadingMore
                    onClicked: Matches.loadMore()
                }
            }
        }
    }
}
