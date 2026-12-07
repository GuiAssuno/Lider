// Subguia "Estatísticas": métricas coletivas e individuais persistidas por temporada,
// incluindo os campeões com mais derrotas de cada membro (RF-A07).
import QtQuick
import QtQuick.Layouts
import Lider
import Lider.Core

ScrollPage {
    id: root
    margin: 0
    readonly property var d: Analysis.data || ({})
    readonly property var s: d.stats || ({})
    readonly property var o: s.overview || ({ winRate: 0, winRateDelta: 0, objectiveControl: 0, objectiveControlDelta: 0, goldPerMin: 0, goldPerMinDelta: 0, objectives: 0, objectivesDelta: 0, kda: 0, kdaDelta: 0, series: ({}) })
    readonly property var memberLosses: s.memberChampionLosses || []
    readonly property int teamGames: Number(d.totalTeamMatches !== undefined ? d.totalTeamMatches : 1)
    readonly property int soloGames: Number(d.totalSoloMatches || 0)
    readonly property bool hasAnyData: teamGames > 0 || soloGames > 0
    readonly property bool wide: width > 860
    property int lossScopeTab: 0   // 0 = Temporada (Equipe + Solo), 1 = Apenas em Equipe

    function fmtSigned(val, suffix) {
        var n = Number(val) || 0
        return (n >= 0 ? "+" : "") + n + (suffix || "")
    }

    // Resumo do volume de partidas salvas no banco na temporada selecionada
    RowLayout {
        visible: root.hasAnyData
        Layout.fillWidth: true
        spacing: 10
        Text {
            Layout.fillWidth: true
            elide: Text.ElideRight
            text: (root.d.seasonLabel || "Temporada") + " salva no banco — "
                  + root.teamGames + " partidas em equipe"
                  + (root.soloGames > 0 ? (" + " + root.soloGames + " individuais dos membros") : "")
            color: Theme.textMuted
            font.pixelSize: Theme.fontXs
        }
        Text {
            text: "Clique em qualquer jogador para abrir o raio-x individual →"
            color: Theme.accent
            font.pixelSize: Theme.fontXs
        }
    }

    EmptyState {
        visible: !root.hasAnyData && !Analysis.loading && !Matches.syncing
        Layout.fillWidth: true
        glyph: Icons.glyph("analysis")
        title: "Nenhuma estatística salva nesta temporada ainda"
        description: "Clique em “Coletar temporada inteira” para baixar e gravar no banco as partidas em equipe e individuais dos membros respeitando o limite da Riot API."
        actionText: "Coletar partidas da temporada"
        onActionClicked: Matches.startSeasonCollection()
    }

    // ---- 1) Campeões que cada membro MAIS PERDE na temporada ----
    NeonCard {
        visible: root.hasAnyData && root.memberLosses.length > 0
        Layout.fillWidth: true
        accent: Theme.red
        title: "Campeões com mais derrotas por membro"
        icon: Icons.glyph("warn")
        headerExtras: NeonTabBar {
            model: ["Temporada (Geral)", "Só em Equipe"]
            currentIndex: root.lossScopeTab
            onActivated: idx => root.lossScopeTab = idx
        }

        Repeater {
            model: root.memberLosses
            delegate: Rectangle {
                id: mLossRow
                required property var modelData
                readonly property var champList: root.lossScopeTab === 1
                                                 ? (modelData.worstInTeam || [])
                                                 : (modelData.worstOverall || [])
                Layout.fillWidth: true
                implicitHeight: Math.max(54, innerLossRow.implicitHeight + 16)
                radius: 9
                color: rowMa.containsMouse ? Theme.alpha(Theme.accent, 0.14) : Theme.alpha(Theme.bg, 0.45)
                border.width: 1
                border.color: Theme.border

                RowLayout {
                    id: innerLossRow
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; margins: 10 }
                    spacing: 12

                    // Identificação do membro com ícone atual da conta
                    RowLayout {
                        Layout.preferredWidth: root.width < 760 ? 150 : 190
                        Layout.minimumWidth: 130
                        spacing: 9
                        Avatar {
                            size: 32
                            text: mLossRow.modelData.nick || "?"
                            source: mLossRow.modelData.iconUrl || ""
                            ring: Theme.accent
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            spacing: 1
                            Text {
                                Layout.fillWidth: true
                                elide: Text.ElideRight
                                text: mLossRow.modelData.nick || "?"
                                color: Theme.text
                                font.pixelSize: Theme.fontMd
                                font.bold: true
                            }
                            Text {
                                Layout.fillWidth: true
                                elide: Text.ElideRight
                                text: (mLossRow.modelData.role || "") + " · "
                                      + (mLossRow.modelData.losses || 0) + "D em " + (mLossRow.modelData.games || 0) + "j"
                                      + ((mLossRow.modelData.altAccounts || []).length > 0
                                         ? (" · +" + mLossRow.modelData.altAccounts.length + " conta(s)")
                                         : "")
                                color: Theme.textMuted
                                font.pixelSize: Theme.fontXs
                            }
                        }
                    }

                    // Pílulas dos campeões em que mais perdeu
                    Flow {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 120
                        spacing: 8

                        Repeater {
                            model: mLossRow.champList
                            delegate: Rectangle {
                                required property var modelData
                                implicitWidth: cPillRow.implicitWidth + 14
                                implicitHeight: 40
                                radius: 8
                                color: Theme.alpha(Theme.red, 0.12)
                                border.width: 1
                                border.color: Theme.alpha(Theme.red, 0.45)

                                RowLayout {
                                    id: cPillRow
                                    anchors.centerIn: parent
                                    spacing: 7
                                    ChampionIcon {
                                        size: 28
                                        source: modelData.championIcon || ""
                                        championId: (modelData.championKey || "").toLowerCase()
                                        name: modelData.championName || modelData.champion || "?"
                                    }
                                    ColumnLayout {
                                        spacing: 0
                                        RowLayout {
                                            spacing: 5
                                            Text {
                                                text: modelData.championName || modelData.champion || "?"
                                                color: Theme.text
                                                font.pixelSize: Theme.fontSm
                                                font.bold: true
                                            }
                                            Text {
                                                text: (modelData.losses || 0) + "D / " + (modelData.wins || 0) + "V"
                                                color: Theme.red
                                                font.pixelSize: Theme.fontXs
                                                font.bold: true
                                            }
                                        }
                                        Text {
                                            text: Number(modelData.winRate || 0).toFixed(0) + "% WR · KDA " + Number(modelData.kda || 0).toFixed(1)
                                            color: Theme.textDim
                                            font.pixelSize: 10
                                        }
                                    }
                                }
                            }
                        }

                        Text {
                            visible: mLossRow.champList.length === 0
                            text: "Nenhuma derrota registrada neste filtro."
                            color: Theme.textMuted
                            font.pixelSize: Theme.fontXs
                        }
                    }

                    Text {
                        visible: root.width >= 720
                        text: "Detalhes →"
                        color: Theme.accent
                        font.pixelSize: Theme.fontXs
                        font.bold: true
                    }
                }

                MouseArea {
                    id: rowMa
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: if (mLossRow.modelData.id) Analysis.openPlayer(mLossRow.modelData.id)
                }
            }
        }
    }

    // ---- 2) KPIs coletivos ----
    GridLayout {
        visible: root.teamGames > 0
        Layout.fillWidth: true
        columns: root.wide ? 4 : 2
        columnSpacing: 14; rowSpacing: 14
        StatCard { label: "Taxa de Vitória"; value: Number(o.winRate || 0).toFixed(1) + "%"; delta: root.fmtSigned(o.winRateDelta, "%"); tint: Theme.accent; glyph: Icons.glyph("trophy"); series: o.series ? (o.series.winRate || []) : [] }
        StatCard { label: "Controle de Objetivos"; value: (o.objectiveControl || 0) + "%"; delta: root.fmtSigned(o.objectiveControlDelta, "%"); tint: Theme.blue; glyph: Icons.glyph("counters"); series: o.series ? (o.series.objectiveControl || []) : [] }
        StatCard { label: "Ouro por Minuto"; value: (Number(o.goldPerMin || 0) / 1000).toFixed(2) + "k"; delta: root.fmtSigned(o.goldPerMinDelta, "%"); tint: Theme.gold; glyph: "●"; series: o.series ? (o.series.goldPerMin || []) : [] }
        StatCard { label: "Objetivos Conquistados"; value: Number(o.objectives || 0).toFixed(1); delta: root.fmtSigned(o.objectivesDelta, ""); tint: Theme.red; glyph: Icons.glyph("tower"); series: o.series ? (o.series.objectives || []) : [] }
    }

    // ---- 3) Radar + marcos de objetivos ----
    GridLayout {
        visible: root.teamGames > 0
        Layout.fillWidth: true
        columns: root.wide ? 2 : 1
        columnSpacing: 14; rowSpacing: 14
        NeonCard {
            Layout.fillWidth: true; Layout.fillHeight: true
            title: "Perfil da equipe"; icon: Icons.glyph("analysis")
            RadarChart { Layout.fillWidth: true; Layout.preferredHeight: 240; axes: root.s.radar || [] }
            Text { text: "KDA coletivo: " + Number(root.o.kda || 0).toFixed(2) + "  (" + root.fmtSigned(root.o.kdaDelta, "") + ")"; color: Theme.textDim; font.pixelSize: Theme.fontSm }
        }
        NeonCard {
            Layout.fillWidth: true; Layout.fillHeight: true
            title: "Tempo médio dos marcos"; icon: Icons.glyph("fast")
            Repeater {
                model: root.s.milestones || []
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    Text { text: modelData.label; color: Theme.textDim; font.pixelSize: Theme.fontMd; Layout.fillWidth: true }
                    Text { text: modelData.time; color: Theme.text; font.pixelSize: Theme.fontLg; font.bold: true }
                }
            }
        }
    }

    // ---- 4) Melhores / piores (sinergias, composições, campeões do time) ----
    Repeater {
        model: root.teamGames > 0 ? [
            { title: "Sinergias (Duplas de Jogadores e Campeões)", icon: "link", data: root.s.synergies || ({ best: [], worst: [] }) },
            { title: "Composições Táticas", icon: "types", data: root.s.compositions || ({ best: [], worst: [] }) },
            { title: "Campeões em Partidas de Equipe", icon: "kills", data: root.s.champions || ({ best: [], worst: [] }) }
        ] : []
        delegate: NeonCard {
            required property var modelData
            Layout.fillWidth: true
            title: modelData.title; icon: Icons.glyph(modelData.icon === "link" ? "teams" : modelData.icon)
            GridLayout {
                Layout.fillWidth: true
                columns: root.wide ? 2 : 1
                columnSpacing: 28; rowSpacing: 12
                ColumnLayout {
                    Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.alignment: Qt.AlignTop
                    Text { text: "MELHORES"; color: Theme.green; font.pixelSize: Theme.fontXs; font.bold: true }
                    RankList { items: modelData.data.best || []; valueColor: Theme.green }
                }
                ColumnLayout {
                    Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.alignment: Qt.AlignTop
                    Text { text: "MAIS DERROTAS / MENOR WR"; color: Theme.red; font.pixelSize: Theme.fontXs; font.bold: true }
                    RankList { items: modelData.data.worst || []; valueColor: Theme.red }
                }
            }
        }
    }

    // ---- 5) Macro: comebacks, throws, fechamento ----
    GridLayout {
        visible: root.teamGames > 0
        Layout.fillWidth: true
        columns: root.wide ? 3 : 1
        columnSpacing: 14; rowSpacing: 14
        NeonCard {
            Layout.fillWidth: true; Layout.fillHeight: true; accent: Theme.green
            title: "Fator Comeback"; icon: Icons.glyph("up")
            Text { text: ((root.s.comebacks && root.s.comebacks.count) || 0) + " viradas"; color: Theme.green; font.pixelSize: Theme.fontXl; font.bold: true }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: (root.s.comebacks && root.s.comebacks.detail) || ""; color: Theme.textDim; font.pixelSize: Theme.fontSm }
            Text {
                visible: root.s.comebacks && root.s.comebacks.champions && root.s.comebacks.champions.length > 0
                Layout.fillWidth: true
                elide: Text.ElideRight
                text: "Campeões: " + ((root.s.comebacks && root.s.comebacks.champions) ? root.s.comebacks.champions.join(", ") : "")
                color: Theme.text; font.pixelSize: Theme.fontSm
            }
        }
        NeonCard {
            Layout.fillWidth: true; Layout.fillHeight: true; accent: Theme.red
            title: "Índice de Throw"; icon: Icons.glyph("warn")
            Text { text: ((root.s.throws && root.s.throws.count) || 0) + " throws (" + ((root.s.throws && root.s.throws.rate) || 0) + "%)"; color: Theme.red; font.pixelSize: Theme.fontXl; font.bold: true }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: (root.s.throws && root.s.throws.detail) || ""; color: Theme.textDim; font.pixelSize: Theme.fontSm }
        }
        NeonCard {
            Layout.fillWidth: true; Layout.fillHeight: true; accent: Theme.blue
            title: "Eficiência de Fechamento"; icon: Icons.glyph("fast")
            Text { text: ((root.s.closing && root.s.closing.avgMinutes) || 0) + " min"; color: Theme.blue; font.pixelSize: Theme.fontXl; font.bold: true }
            Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: ((root.s.closing && root.s.closing.detail) || "") + ". Média geral: " + ((root.s.closing && root.s.closing.referenceMinutes) || 0) + " min."; color: Theme.textDim; font.pixelSize: Theme.fontSm }
        }
    }

    // ---- 6) Matchups por rota ----
    NeonCard {
        visible: root.teamGames > 0
        Layout.fillWidth: true
        title: "Matchups por rota"; icon: Icons.glyph("counters")
        DataTable {
            visible: (root.s.matchups || []).length > 0
            columns: [
                { key: "lane", title: "ROTA", weight: 1.0 },
                { key: "champion", title: "CAMPEÃO", weight: 1.3 },
                { key: "vs", title: "CONTRA", weight: 1.3 },
                { key: "winRate", title: "WIN RATE", weight: 1, align: "right", kind: "percent" },
                { key: "gd15", title: "GD@15", weight: 1, align: "right", kind: "signed" },
                { key: "csd15", title: "CSD@15", weight: 1, align: "right", kind: "signed" },
                { key: "games", title: "PARTIDAS", weight: 1, align: "right" } ]
            rows: root.s.matchups || []
        }
        Text {
            visible: (root.s.matchups || []).length === 0
            text: "Sem dados suficientes de matchups por rota ainda."
            color: Theme.textMuted
            font.pixelSize: Theme.fontSm
        }
    }
}
