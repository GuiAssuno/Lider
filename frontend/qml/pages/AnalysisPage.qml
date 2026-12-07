// Análise do Time (RF-A01..A04): cabeçalho + subguias à esquerda; Elenco e Grupos reais na coluna à direita.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Lider
import Lider.Core

Item {
    id: root
    readonly property var defaultRoles: ["Top", "Jungle", "Mid", "ADC", "Sup"]
    // Elenco vem diretamente do time ativo cadastrado (App.activeTeam.members),
    // exibindo a rota escolhida e o maior elo (league-v4 / análise / "Sem elo").
    readonly property var members: {
        var teamMembers = App.activeTeam.members || []
        var analysisMembers = Analysis.data.members || []
        var out = []
        for (var i = 0; i < teamMembers.length; i++) {
            var tm = teamMembers[i]
            var rank = tm.rank || ""
            var iconUrl = tm.iconUrl || ""
            var altAccs = tm.altAccounts || []
            var wr = -1
            var gms = 0
            for (var j = 0; j < analysisMembers.length; j++) {
                var am = analysisMembers[j]
                if (am.id === tm.id || (am.nick && am.nick.toLowerCase() === (tm.nick || "").toLowerCase())) {
                    if (rank === "" && am.rank) rank = am.rank
                    if (iconUrl === "" && am.iconUrl) iconUrl = am.iconUrl
                    if (altAccs.length === 0 && am.altAccounts) altAccs = am.altAccounts
                    if (am.games !== undefined && Number(am.games) > 0) {
                        gms = Number(am.games)
                        wr = Number(am.winRate || 0)
                    }
                    break
                }
            }
            out.push({
                id: tm.id || ("m" + i),
                nick: tm.nick || "?",
                tag: tm.tag || "",
                role: tm.role || defaultRoles[i % defaultRoles.length],
                rank: rank !== "" ? rank : "Sem elo",
                iconUrl: iconUrl,
                altAccounts: altAccs,
                games: gms,
                winRate: wr
            })
        }
        return out
    }
    readonly property var realGroups: Matches.summary.groups || []
    property int tab: 0
    readonly property var tabFiles: ["analysis/GeneralTab.qml", "analysis/StatsTab.qml", "analysis/RecordsTab.qml"]

    Component.onCompleted: {
        Analysis.ensureLoaded()
        Matches.ensureSummaryLoaded()
    }

    LoadingBar {
        anchors { top: parent.top; left: parent.left; right: parent.right }
        running: Analysis.loading || Matches.syncing
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: root.width < 980 ? 14 : 24
        spacing: root.width < 980 ? 12 : 18

        // ---- Conteúdo principal (Layout.minimumWidth: 0 impede invadir a coluna do Elenco) ----
        ColumnLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Layout.fillHeight: true
            spacing: 14

            TeamHeader {
                updatedAt: Matches.summary.updatedAt || Analysis.data.updatedAt || ""
                onRefresh: { Matches.syncNow(); Analysis.reload() }
            }

            // Jogador aberto => tela individual; senão => subguias do time
            Loader {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.fillHeight: true
                active: Analysis.playerOpen
                visible: active
                source: "analysis/PlayerDetail.qml"
            }
            ColumnLayout {
                visible: !Analysis.playerOpen
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Layout.fillHeight: true
                spacing: 10

                Flow {
                    Layout.fillWidth: true
                    spacing: 10

                    NeonTabBar {
                        model: ["Geral", "Estatísticas", "Recordes"]
                        currentIndex: root.tab
                        onActivated: i => root.tab = i
                    }

                    Row {
                        spacing: 8

                        NeonComboBox {
                            width: 168
                            implicitHeight: 34
                            font.pixelSize: Theme.fontSm
                            model: Analysis.seasonOptions
                            currentIndex: Analysis.seasonIndex
                            onActivated: idx => Analysis.selectSeasonIndex(idx)
                        }

                        NeonButton {
                            compact: true
                            anchors.verticalCenter: parent.verticalCenter
                            variant: Matches.collectingSeason ? "danger" : "ghost"
                            glyph: Icons.glyph("refresh")
                            text: Matches.collectingSeason ? "Pausar coleta" : "Coletar temporada"
                            onClicked: {
                                if (Matches.collectingSeason)
                                    Matches.stopSeasonCollection()
                                else
                                    Matches.startSeasonCollection()
                            }
                        }
                    }
                }

                Text {
                    visible: Matches.syncStatus !== ""
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    text: Matches.syncStatus
                    color: Matches.collectingSeason ? Theme.gold : Theme.textDim
                    font.pixelSize: Theme.fontXs
                }

                Loader {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    Layout.fillHeight: true
                    active: root.tab === 0 || Analysis.data.stats !== undefined
                    source: root.tabFiles[root.tab]
                }
            }
        }

        // ---- Coluna direita: Elenco em cima + Grupos reais do time embaixo ----
        ColumnLayout {
            Layout.preferredWidth: root.width < 960 ? 225 : (root.width < 1180 ? 260 : 295)
            Layout.minimumWidth: 205
            Layout.maximumWidth: 300
            Layout.fillHeight: true
            spacing: 14

            // 1) Elenco (RF-A02) — clique abre o perfil individual (RF-A03)
            NeonCard {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(Math.max(210, root.height * 0.54), Math.max(140, 78 + root.members.length * 56))
                title: "Elenco"
                fillBody: true
                icon: Icons.glyph("teams")
                headerExtras: Text { text: root.members.length + " jogadores"; color: Theme.textMuted; font.pixelSize: Theme.fontXs }

                ListView {
                    id: roster
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 5
                    model: root.members
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                    delegate: Rectangle {
                        id: mrow
                        required property var modelData
                        width: roster.width
                        height: 50
                        radius: 10
                        color: Analysis.playerOpen && Analysis.player.id === modelData.id ? Theme.alpha(Theme.accent, 0.25)
                               : (ma.containsMouse ? Theme.alpha(Theme.accent, 0.12) : Theme.alpha(Theme.bg, 0.45))
                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: 7
                            spacing: 9
                            Avatar { size: 34; text: mrow.modelData.nick; source: mrow.modelData.iconUrl || ""; ring: Theme.accent }
                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                spacing: 0
                                Text { text: mrow.modelData.nick; color: Theme.text; font.pixelSize: Theme.fontMd; font.bold: true; elide: Text.ElideRight; Layout.fillWidth: true }
                                Text {
                                    text: mrow.modelData.role + " · " + mrow.modelData.rank
                                          + (mrow.modelData.games > 0 ? (" · " + mrow.modelData.winRate.toFixed(0) + "% WR") : "")
                                          + ((mrow.modelData.altAccounts || []).length > 0 ? (" · +" + mrow.modelData.altAccounts.length) : "")
                                    color: Theme.textDim
                                    font.pixelSize: Theme.fontXs
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                            }
                        }
                        MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: Analysis.openPlayer(mrow.modelData.id) }
                    }
                }
            }

            // 2) Grupos reais (Quinteto / Quarteto / Trio / Duo) na mesma coluna embaixo do Elenco
            NeonCard {
                Layout.fillWidth: true
                Layout.fillHeight: true
                title: "Grupos do Time"
                fillBody: true
                icon: Icons.glyph("history")
                headerExtras: Text {
                    text: (Matches.summary.totalMatches || 0) + " partidas"
                    color: Theme.textMuted; font.pixelSize: Theme.fontXs
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: root.realGroups.length === 0
                    ColumnLayout {
                        anchors.centerIn: parent
                        width: parent.width - 12
                        spacing: 8
                        Text {
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            horizontalAlignment: Text.AlignHCenter
                            text: Matches.syncing
                                  ? "Sincronizando partidas do time…"
                                  : "Nenhuma partida conjunta ainda. Sincronize para ver Quintetos, Quartetos, Trios e Duos reais."
                            color: Theme.textMuted
                            font.pixelSize: Theme.fontXs
                        }
                        NeonButton {
                            Layout.alignment: Qt.AlignHCenter
                            visible: !Matches.syncing
                            text: "Sincronizar"
                            variant: "ghost"
                            onClicked: Matches.syncNow()
                        }
                    }
                }

                ListView {
                    id: groupList
                    visible: root.realGroups.length > 0
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 10
                    model: root.realGroups
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    delegate: ColumnLayout {
                        id: grpBlock
                        required property var modelData
                        width: groupList.width - 4
                        spacing: 5

                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: grpBlock.modelData.label.toUpperCase()
                                color: Theme.accent
                                font.pixelSize: Theme.fontXs
                                font.bold: true
                            }
                            Item { Layout.fillWidth: true }
                            Text {
                                text: (grpBlock.modelData.lineups || []).length + " formação(ões)"
                                color: Theme.textMuted
                                font.pixelSize: 10
                            }
                        }

                        Repeater {
                            model: grpBlock.modelData.lineups || []
                            delegate: Rectangle {
                                required property var modelData
                                Layout.fillWidth: true
                                implicitHeight: lineupCol.implicitHeight + 12
                                radius: 8
                                color: Theme.alpha(Theme.bg, 0.48)
                                border.width: 1
                                border.color: Theme.border

                                ColumnLayout {
                                    id: lineupCol
                                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 8 }
                                    spacing: 3
                                    Text {
                                        Layout.fillWidth: true
                                        wrapMode: Text.WordWrap
                                        text: (modelData.members || []).join(" · ")
                                        color: Theme.text
                                        font.pixelSize: Theme.fontXs
                                        font.bold: true
                                    }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Text {
                                            text: (modelData.games || 0) + (modelData.games === 1 ? " partida" : " partidas")
                                            color: Theme.textMuted
                                            font.pixelSize: 10
                                        }
                                        Item { Layout.fillWidth: true }
                                        Text {
                                            text: Number(modelData.winRate || 0).toFixed(1) + "% WR"
                                            color: Number(modelData.winRate || 0) >= 50 ? Theme.green : Theme.red
                                            font.pixelSize: Theme.fontXs
                                            font.bold: true
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
