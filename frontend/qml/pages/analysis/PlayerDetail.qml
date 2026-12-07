// Estatísticas individuais por temporada: KPIs, Campeões que mais perde, Pool completo e Solo x Equipe (RF-A03).
import QtQuick
import QtQuick.Layouts
import Lider
import Lider.Core

ScrollPage {
    id: root
    margin: 0
    readonly property var defaultRoles: ["Top", "Jungle", "Mid", "ADC", "Sup"]
    readonly property var p: Analysis.player || ({})
    property int scopeIdx: 0   // 0 = Temporada (Geral), 1 = Em Equipe, 2 = Solo

    readonly property var activeScope: {
        var sc = p.scopes || null
        if (!sc) return p
        if (scopeIdx === 1) return sc.team || p
        if (scopeIdx === 2) return sc.solo || p
        return sc.geral || p
    }
    readonly property var poolList: activeScope.pool || p.pool || []
    readonly property var mostLostList: activeScope.mostLost || p.mostLostChampions || []

    readonly property var info: {
        var tm = App.activeTeam.members || []
        for (var i = 0; i < tm.length; i++) {
            if (tm[i].id === p.id) {
                var rk = tm[i].rank || p.rank || ""
                var alts = (tm[i].altAccounts && tm[i].altAccounts.length > 0)
                           ? tm[i].altAccounts : (p.altAccounts || [])
                return ({
                    id: tm[i].id || p.id || "",
                    nick: tm[i].nick || p.nick || "?",
                    tag: tm[i].tag || p.tag || "",
                    role: tm[i].role || p.role || defaultRoles[i % defaultRoles.length],
                    rank: rk !== "" ? rk : "Sem elo",
                    iconUrl: tm[i].iconUrl || p.iconUrl || "",
                    altAccounts: alts
                })
            }
        }
        return ({
            id: p.id || "",
            nick: p.nick || "?",
            tag: p.tag || "",
            role: p.role || "",
            rank: p.rank || "Sem elo",
            iconUrl: p.iconUrl || "",
            altAccounts: p.altAccounts || []
        })
    }

    // ---- Cabeçalho do jogador + Seletor de temporada/escopo ----
    RowLayout {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: 12

        NeonButton {
            compact: true
            text: "Voltar ao time"
            glyph: Icons.glyph("back")
            variant: "ghost"
            onClicked: Analysis.closePlayer()
        }
        Avatar { size: 46; text: root.info.nick; source: root.info.iconUrl || ""; ring: Theme.accent }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 0
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                Text {
                    Layout.maximumWidth: 260
                    elide: Text.ElideRight
                    text: root.info.nick + (root.info.tag !== "" ? ("#" + root.info.tag) : "")
                    color: Theme.text
                    font.pixelSize: Theme.fontXl
                    font.bold: true
                }
                Rectangle {
                    visible: (root.info.altAccounts || []).length > 0
                    implicitWidth: combTxt.implicitWidth + 12
                    implicitHeight: 20
                    radius: 10
                    color: Theme.alpha(Theme.gold, 0.16)
                    border.width: 1
                    border.color: Theme.alpha(Theme.gold, 0.55)
                    Text {
                        id: combTxt
                        anchors.centerIn: parent
                        text: "+" + (root.info.altAccounts || []).length + " conta(s)"
                        color: Theme.gold
                        font.pixelSize: Theme.fontXs
                        font.bold: true
                    }
                }
                Item { Layout.fillWidth: true }
            }
            Text {
                Layout.fillWidth: true
                elide: Text.ElideRight
                text: root.info.role + " · " + root.info.rank
                      + (root.activeScope.games !== undefined
                         ? (" · " + (root.activeScope.wins || 0) + "V / " + (root.activeScope.losses || 0) + "D (" + (root.activeScope.games || 0) + " jogos combinados)")
                         : "")
                color: Theme.textDim
                font.pixelSize: Theme.fontSm
            }
        }

        NeonButton {
            compact: true
            variant: "ghost"
            glyph: Icons.glyph("user")
            text: (root.info.altAccounts || []).length > 0
                  ? ("Contas (" + (1 + root.info.altAccounts.length) + ")")
                  : "Gerenciar contas"
            onClicked: athleteAccountsDlg.openForTeamAthlete(App.activeTeamId, root.info)
        }

        NeonComboBox {
            implicitWidth: root.width < 880 ? 150 : 180
            implicitHeight: 34
            font.pixelSize: Theme.fontSm
            model: Analysis.seasonOptions
            currentIndex: Analysis.seasonIndex
            onActivated: idx => Analysis.selectSeasonIndex(idx)
        }
    }

    // ---- Pílulas das contas combinadas neste atleta ----
    Flow {
        visible: (root.info.altAccounts || []).length > 0
        Layout.fillWidth: true
        spacing: 8

        Rectangle {
            implicitWidth: primPill.implicitWidth + 16
            implicitHeight: 28
            radius: 14
            color: Theme.alpha(Theme.gold, 0.14)
            border.width: 1
            border.color: Theme.alpha(Theme.gold, 0.55)

            RowLayout {
                id: primPill
                anchors.centerIn: parent
                spacing: 6
                Avatar { size: 18; text: root.info.nick; source: root.info.iconUrl || ""; ring: Theme.gold }
                Text {
                    text: Icons.glyph("goals") + " " + root.info.nick + (root.info.tag !== "" ? ("#" + root.info.tag) : "") + " (Principal)"
                    color: Theme.gold
                    font.pixelSize: Theme.fontXs
                    font.bold: true
                }
            }
        }

        Repeater {
            model: root.info.altAccounts || []
            delegate: Rectangle {
                required property var modelData
                implicitWidth: secPill.implicitWidth + 16
                implicitHeight: 28
                radius: 14
                color: Theme.alpha(Theme.accent, 0.12)
                border.width: 1
                border.color: Theme.alpha(Theme.accent, 0.45)

                RowLayout {
                    id: secPill
                    anchors.centerIn: parent
                    spacing: 6
                    Avatar { size: 18; text: modelData.nick || "?"; source: modelData.iconUrl || ""; ring: Theme.accent }
                    Text {
                        text: (modelData.nick || "?")
                              + (modelData.tag ? ("#" + modelData.tag) : "")
                              + (modelData.rank && modelData.rank !== "Sem elo" ? (" · " + modelData.rank) : "")
                        color: Theme.text
                        font.pixelSize: Theme.fontXs
                    }
                }
            }
        }
    }

    AthleteAccountsDialog { id: athleteAccountsDlg }

    RowLayout {
        Layout.fillWidth: true
        spacing: 10
        NeonTabBar {
            model: ["Temporada (Geral)", "Em Equipe", "Solo"]
            currentIndex: root.scopeIdx
            onActivated: idx => root.scopeIdx = idx
        }
        Item { Layout.fillWidth: true }
    }

    // ---- KPIs individuais ----
    GridLayout {
        Layout.fillWidth: true
        columns: root.width > 920 ? 5 : (root.width > 620 ? 3 : 2)
        columnSpacing: 12; rowSpacing: 12
        StatCard { label: "Win Rate"; value: Number(root.activeScope.winRate !== undefined ? root.activeScope.winRate : 0).toFixed(1) + "%"; tint: Theme.green }
        StatCard { label: "KDA"; value: Number(root.activeScope.kda || 0).toFixed(2); tint: Theme.accent }
        StatCard { label: "Participação (KP)"; value: Number(root.activeScope.kp || 0).toFixed(0) + "%"; tint: Theme.blue }
        StatCard { label: "Visão / min"; value: Number(root.activeScope.visionPerMin || 0).toFixed(2); tint: Theme.teal }
        StatCard { label: "Farm (CS / min)"; value: Number(root.activeScope.csPerMin || 0).toFixed(1); tint: Theme.gold }
    }

    // ---- Campeões que MAIS PERDE + Pool de campeões ----
    GridLayout {
        Layout.fillWidth: true
        columns: root.width > 820 ? 2 : 1
        columnSpacing: 14; rowSpacing: 14

        // 1) Campeões com mais derrotas
        NeonCard {
            Layout.fillWidth: true; Layout.fillHeight: true
            accent: Theme.red
            title: "Campeões que mais perde"
            icon: Icons.glyph("warn")
            headerExtras: Text {
                text: root.mostLostList.length + " campeões"
                color: Theme.textMuted; font.pixelSize: Theme.fontXs
            }

            Repeater {
                model: root.mostLostList.slice(0, 8)
                delegate: Rectangle {
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: 46
                    radius: 8
                    color: Theme.alpha(Theme.red, 0.10)
                    border.width: 1
                    border.color: Theme.alpha(Theme.red, 0.35)

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 8
                        anchors.rightMargin: 8
                        spacing: 10

                        ChampionIcon {
                            size: 32
                            source: modelData.championIcon || ""
                            championId: (modelData.championKey || modelData.champion || "").toLowerCase()
                            name: modelData.championName || modelData.champion || "?"
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            spacing: 0
                            Text {
                                Layout.fillWidth: true
                                elide: Text.ElideRight
                                text: modelData.championName || modelData.champion || "?"
                                color: Theme.text
                                font.pixelSize: Theme.fontMd
                                font.bold: true
                            }
                            Text {
                                Layout.fillWidth: true
                                elide: Text.ElideRight
                                text: "KDA " + Number(modelData.kda || 0).toFixed(2)
                                      + (modelData.csPerMin ? (" · " + Number(modelData.csPerMin).toFixed(1) + " CS/m") : "")
                                color: Theme.textMuted
                                font.pixelSize: Theme.fontXs
                            }
                        }
                        ColumnLayout {
                            spacing: 0
                            Text {
                                Layout.alignment: Qt.AlignRight
                                text: (modelData.losses || 0) + (modelData.losses === 1 ? " derrota" : " derrotas")
                                color: Theme.red
                                font.pixelSize: Theme.fontSm
                                font.bold: true
                            }
                            Text {
                                Layout.alignment: Qt.AlignRight
                                text: (modelData.wins || 0) + "V / " + (modelData.losses || 0) + "D · " + Number(modelData.winRate || 0).toFixed(0) + "% WR"
                                color: Theme.textDim
                                font.pixelSize: 10
                            }
                        }
                    }
                }
            }

            Text {
                visible: root.mostLostList.length === 0
                text: "Nenhuma derrota registrada neste recorte."
                color: Theme.textMuted
                font.pixelSize: Theme.fontSm
            }
        }

        // 2) Pool completo de campeões (Mais jogados)
        NeonCard {
            Layout.fillWidth: true; Layout.fillHeight: true
            title: "Pool de campeões (Mais jogados)"
            icon: Icons.glyph("kills")
            headerExtras: Text {
                text: root.poolList.length + " campeões"
                color: Theme.textMuted; font.pixelSize: Theme.fontXs
            }

            Repeater {
                model: root.poolList.slice(0, 8)
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 10
                    ChampionIcon {
                        size: 32
                        source: modelData.championIcon || ""
                        championId: (modelData.championKey || modelData.champion || "").toLowerCase()
                        name: modelData.championName || modelData.champion || "?"
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: 0
                        Text {
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            text: modelData.championName || modelData.champion || "?"
                            color: Theme.text
                            font.pixelSize: Theme.fontMd
                            font.bold: true
                        }
                        Text {
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            text: (modelData.wins !== undefined ? (modelData.wins + "V / " + modelData.losses + "D · ") : "")
                                  + (modelData.games || 0) + " partidas"
                                  + (modelData.kda !== undefined ? (" · KDA " + Number(modelData.kda).toFixed(2)) : "")
                            color: Theme.textMuted
                            font.pixelSize: Theme.fontXs
                        }
                    }
                    Text {
                        text: Number(modelData.winRate || 0).toFixed(1) + "%"
                        color: Number(modelData.winRate || 0) >= 50 ? Theme.green : Theme.red
                        font.pixelSize: Theme.fontMd
                        font.bold: true
                        Layout.preferredWidth: 58
                        horizontalAlignment: Text.AlignRight
                    }
                }
            }

            Text {
                visible: root.poolList.length === 0
                text: "Nenhuma partida registrada para este jogador ainda."
                color: Theme.textMuted
                font.pixelSize: Theme.fontSm
            }
        }
    }

    // ---- Comparativo Solo vs. em Equipe ----
    NeonCard {
        Layout.fillWidth: true
        title: "Comparativo Solo vs. em Equipe"
        icon: Icons.glyph("teams")
        readonly property var svt: root.p.soloVsTeam || ({ solo: ({ winRate: 0, kda: 0, games: 0 }), team: ({ winRate: 0, kda: 0, games: 0 }) })

        Text {
            text: "TAXA DE VITÓRIA  —  Solo (" + (parent.svt.solo.games || 0) + " jogos) vs. Com o Time (" + (parent.svt.team.games || 0) + " jogos)"
            color: Theme.textMuted; font.pixelSize: Theme.fontXs; font.bold: true
        }
        BarRow { label: "Solo"; value: Number(parent.svt.solo.winRate || 0); barColor: Theme.blue }
        BarRow { label: "Com o time"; value: Number(parent.svt.team.winRate || 0); barColor: Theme.accent }
        Text { Layout.topMargin: 8; text: "KDA MÉDIO"; color: Theme.textMuted; font.pixelSize: Theme.fontXs; font.bold: true }
        BarRow { label: "Solo"; value: Number(parent.svt.solo.kda || 0); maxValue: 6; suffix: ""; barColor: Theme.blue }
        BarRow { label: "Com o time"; value: Number(parent.svt.team.kda || 0); maxValue: 6; suffix: ""; barColor: Theme.accent }
    }
}
