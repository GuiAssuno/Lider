// Treino > Diagnóstico Individual (Micro Play, Macro Play, Erros Explicados e Plano de Treino).
import QtQuick
import QtQuick.Layouts
import Lider
import Lider.Core

Item {
    id: root
    readonly property var athletes: Training.data.athletes || []
    readonly property var rep: Training.data.selectedAthlete || ({})
    readonly property var prof: rep.profile || ({})
    readonly property var scores: rep.scores || ({})
    readonly property var microMetrics: rep.microMetrics || []
    readonly property var macroMetrics: rep.macroMetrics || []
    readonly property var strengths: rep.strengths || []
    readonly property var weaknesses: rep.weaknesses || []
    readonly property var trainingPlan: rep.trainingPlan || []
    readonly property var svt: rep.soloVsTeam || ({})
    readonly property var recentMatches: rep.recentMatches || []
    readonly property bool hasGames: Number(prof.totalGames || 0) > 0

    Component.onCompleted: Training.ensureLoaded()

    function scoreColor(val) {
        var v = Number(val || 0)
        if (v >= 78) return Theme.green
        if (v >= 58) return Theme.gold
        return Theme.red
    }

    function statusColor(st) {
        if (st === "strong") return Theme.green
        if (st === "weak") return Theme.red
        return Theme.accent
    }

    LoadingBar {
        anchors { top: parent.top; left: parent.left; right: parent.right }
        running: Training.loading || Training.syncing
    }

    ScrollPage {
        anchors.fill: parent

        PageHeader {
            title: "Treino Individual & Coaching"
            subtitle: "Escolha um atleta para analisar Micro e Macro Play em todas as suas contas (Solo e Equipe)."

            NeonComboBox {
                implicitWidth: 168
                implicitHeight: 36
                font.pixelSize: Theme.fontSm
                model: Analysis.seasonOptions
                currentIndex: Analysis.seasonIndex
                onActivated: idx => Analysis.selectSeasonIndex(idx)
            }
            NeonButton {
                compact: true
                text: Training.syncing ? "Sincronizando…" : "Puxar histórico do atleta"
                glyph: Icons.glyph("refresh")
                enabled: !Training.syncing && Training.selectedPlayerId !== ""
                onClicked: Training.syncSelectedPlayer()
            }
            NeonButton {
                compact: true
                text: "Atualizar"
                variant: "ghost"
                onClicked: Training.reload()
            }
        }

        Text {
            visible: Training.syncStatus !== ""
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            text: Training.syncStatus
            color: Training.syncing ? Theme.gold : Theme.green
            font.pixelSize: Theme.fontSm
        }

        Text {
            visible: Training.error !== ""
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            text: Training.error
            color: Theme.red
            font.pixelSize: Theme.fontSm
        }

        // ---- Seletor de Atleta do Time ----
        NeonCard {
            Layout.fillWidth: true
            title: "Escolha o atleta do time"
            icon: Icons.glyph("teams")
            headerExtras: Text {
                text: root.athletes.length + " atletas · todas as contas combinadas"
                color: Theme.textMuted
                font.pixelSize: Theme.fontXs
            }

            Flow {
                Layout.fillWidth: true
                spacing: 10

                Repeater {
                    model: root.athletes
                    delegate: Rectangle {
                        id: athPill
                        required property var modelData
                        readonly property bool selected: modelData.id === Training.selectedPlayerId
                        readonly property int altCnt: (modelData.altAccounts || []).length
                        implicitWidth: Math.max(178, pillRow.implicitWidth + 22)
                        implicitHeight: 54
                        radius: 12
                        color: selected ? Theme.alpha(Theme.accent, 0.24)
                                        : (pma.containsMouse ? Theme.alpha(Theme.accent, 0.12) : Theme.alpha(Theme.bg, 0.55))
                        border.width: selected ? 2 : 1
                        border.color: selected ? Theme.accent : Theme.border

                        RowLayout {
                            id: pillRow
                            anchors.centerIn: parent
                            spacing: 10

                            Avatar {
                                size: 34
                                text: athPill.modelData.nick || "?"
                                source: athPill.modelData.iconUrl || ""
                                ring: athPill.selected ? Theme.gold : Theme.accent
                            }
                            ColumnLayout {
                                spacing: 1
                                RowLayout {
                                    spacing: 5
                                    Text {
                                        text: athPill.modelData.nick || "?"
                                        color: Theme.text
                                        font.pixelSize: Theme.fontMd
                                        font.bold: true
                                    }
                                    Text {
                                        visible: athPill.altCnt > 0
                                        text: "+" + athPill.altCnt
                                        color: Theme.gold
                                        font.pixelSize: Theme.fontXs
                                        font.bold: true
                                    }
                                }
                                Text {
                                    text: (athPill.modelData.role || "") + " · "
                                          + (athPill.modelData.totalGames || 0) + " jogos ("
                                          + (athPill.modelData.soloGames || 0) + "S / "
                                          + (athPill.modelData.teamGames || 0) + "T)"
                                    color: Theme.textDim
                                    font.pixelSize: Theme.fontXs
                                }
                            }
                        }

                        MouseArea {
                            id: pma
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: Training.selectPlayer(athPill.modelData.id)
                        }
                    }
                }
            }
        }

        // ---- Estado vazio quando o atleta ainda não tem partidas sincronizadas ----
        EmptyState {
            visible: !root.hasGames && !Training.loading && root.athletes.length > 0
            Layout.fillWidth: true
            Layout.topMargin: 24
            glyph: Icons.glyph("training")
            title: "Nenhuma partida sincronizada para " + (root.prof.nick || "este atleta")
            description: "Clique em \"Puxar histórico do atleta\" para coletar partidas Solo e em Equipe de todas as contas vinculadas e gerar o diagnóstico completo de Micro e Macro Play."
            actionText: "Puxar histórico agora"
            onActionClicked: Training.syncSelectedPlayer()
        }

        // ---- Resumo do Atleta + Notas (Geral / Micro / Macro) + Radar 6 Eixos ----
        GridLayout {
            visible: root.hasGames
            Layout.fillWidth: true
            columns: root.width > 980 ? 2 : 1
            columnSpacing: 14
            rowSpacing: 14

            NeonCard {
                Layout.fillWidth: true
                Layout.fillHeight: true
                accent: Theme.accent
                title: "Perfil & Notas de Jogabilidade"
                icon: Icons.glyph("user")

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 12

                    Avatar {
                        size: 54
                        text: root.prof.nick || "?"
                        source: root.prof.iconUrl || ""
                        ring: Theme.gold
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: 2
                        Text {
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            text: (root.prof.nick || "?") + (root.prof.tag ? ("#" + root.prof.tag) : "")
                            color: Theme.text
                            font.pixelSize: Theme.fontXl
                            font.bold: true
                        }
                        Text {
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            text: (root.prof.role || "") + " · " + (root.prof.rank || "Sem elo")
                                  + " · " + (root.prof.wins || 0) + "V / " + (root.prof.losses || 0) + "D ("
                                  + Number(root.prof.winRate || 0).toFixed(1) + "% WR)"
                            color: Theme.textDim
                            font.pixelSize: Theme.fontSm
                        }
                        Text {
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            text: (root.prof.totalGames || 0) + " partidas analisadas ("
                                  + (root.prof.soloGames || 0) + " Solo · "
                                  + (root.prof.teamGames || 0) + " Em Equipe) · "
                                  + (1 + (root.prof.altAccounts || []).length) + " conta(s)"
                            color: Theme.textMuted
                            font.pixelSize: Theme.fontXs
                        }
                    }
                }

                // Pílulas das contas combinadas
                Flow {
                    visible: (root.prof.altAccounts || []).length > 0
                    Layout.fillWidth: true
                    spacing: 6
                    Rectangle {
                        implicitWidth: pAccTxt.implicitWidth + 14
                        implicitHeight: 24
                        radius: 12
                        color: Theme.alpha(Theme.gold, 0.14)
                        border.width: 1
                        border.color: Theme.alpha(Theme.gold, 0.5)
                        Text {
                            id: pAccTxt
                            anchors.centerIn: parent
                            text: Icons.glyph("goals") + " " + (root.prof.nick || "") + " (Principal)"
                            color: Theme.gold
                            font.pixelSize: Theme.fontXs
                            font.bold: true
                        }
                    }
                    Repeater {
                        model: root.prof.altAccounts || []
                        delegate: Rectangle {
                            required property var modelData
                            implicitWidth: sAccTxt.implicitWidth + 14
                            implicitHeight: 24
                            radius: 12
                            color: Theme.alpha(Theme.accent, 0.14)
                            border.width: 1
                            border.color: Theme.alpha(Theme.accent, 0.45)
                            Text {
                                id: sAccTxt
                                anchors.centerIn: parent
                                text: (modelData.nick || "") + (modelData.tag ? ("#" + modelData.tag) : "")
                                color: Theme.text
                                font.pixelSize: Theme.fontXs
                            }
                        }
                    }
                }

                // 3 Notas Principais: Geral, Micro Play, Macro Play
                GridLayout {
                    Layout.fillWidth: true
                    columns: 3
                    columnSpacing: 10
                    rowSpacing: 10

                    StatCard {
                        label: "Nota Geral"
                        value: (root.scores.overall || 0) + "/100"
                        tint: root.scoreColor(root.scores.overall)
                    }
                    StatCard {
                        label: "Micro Play"
                        value: (root.scores.micro || 0) + "/100"
                        tint: root.scoreColor(root.scores.micro)
                    }
                    StatCard {
                        label: "Macro Play"
                        value: (root.scores.macro || 0) + "/100"
                        tint: root.scoreColor(root.scores.macro)
                    }
                }
            }

            NeonCard {
                Layout.fillWidth: true
                Layout.fillHeight: true
                title: "Radar de Fundamentos (Micro & Macro)"
                icon: Icons.glyph("analysis")
                RadarChart {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 240
                    axes: root.scores.radar || []
                }
            }
        }

        // ---- Estatísticas Detalhadas: MICRO PLAY vs. MACRO PLAY ----
        GridLayout {
            visible: root.hasGames
            Layout.fillWidth: true
            columns: root.width > 940 ? 2 : 1
            columnSpacing: 14
            rowSpacing: 14

            NeonCard {
                Layout.fillWidth: true
                Layout.fillHeight: true
                accent: Theme.blue
                title: "Micro Play — Mecânica, Lane & Combate"
                icon: Icons.glyph("fast")
                headerExtras: Text {
                    text: "Nota " + (root.scores.micro || 0) + "/100"
                    color: root.scoreColor(root.scores.micro)
                    font.pixelSize: Theme.fontSm
                    font.bold: true
                }

                Repeater {
                    model: root.microMetrics
                    delegate: ColumnLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 3
                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                Layout.fillWidth: true
                                elide: Text.ElideRight
                                text: modelData.label
                                color: Theme.text
                                font.pixelSize: Theme.fontSm
                                font.bold: true
                            }
                            Text {
                                text: modelData.value + (modelData.unit || "")
                                color: root.statusColor(modelData.status)
                                font.pixelSize: Theme.fontMd
                                font.bold: true
                            }
                        }
                        BarRow {
                            label: ""
                            labelWidth: 0
                            value: Number(modelData.score || 0)
                            maxValue: 100
                            valueText: modelData.benchmarkText || ""
                            barColor: root.statusColor(modelData.status)
                        }
                    }
                }
            }

            NeonCard {
                Layout.fillWidth: true
                Layout.fillHeight: true
                accent: Theme.teal
                title: "Macro Play — Visão, Rotações & Objetivos"
                icon: Icons.glyph("tower")
                headerExtras: Text {
                    text: "Nota " + (root.scores.macro || 0) + "/100"
                    color: root.scoreColor(root.scores.macro)
                    font.pixelSize: Theme.fontSm
                    font.bold: true
                }

                Repeater {
                    model: root.macroMetrics
                    delegate: ColumnLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 3
                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                Layout.fillWidth: true
                                elide: Text.ElideRight
                                text: modelData.label
                                color: Theme.text
                                font.pixelSize: Theme.fontSm
                                font.bold: true
                            }
                            Text {
                                text: modelData.value + (modelData.unit || "")
                                color: root.statusColor(modelData.status)
                                font.pixelSize: Theme.fontMd
                                font.bold: true
                            }
                        }
                        BarRow {
                            label: ""
                            labelWidth: 0
                            value: Number(modelData.score || 0)
                            maxValue: 100
                            valueText: modelData.benchmarkText || ""
                            barColor: root.statusColor(modelData.status)
                        }
                    }
                }
            }
        }

        // ---- Pontos Fortes ----
        NeonCard {
            visible: root.hasGames && root.strengths.length > 0
            Layout.fillWidth: true
            accent: Theme.green
            title: "Pontos Fortes de " + (root.prof.nick || "Atleta")
            icon: Icons.glyph("check")

            GridLayout {
                Layout.fillWidth: true
                columns: root.width > 940 ? 2 : 1
                columnSpacing: 12
                rowSpacing: 10

                Repeater {
                    model: root.strengths
                    delegate: Rectangle {
                        required property var modelData
                        Layout.fillWidth: true
                        implicitHeight: strCol.implicitHeight + 20
                        radius: 10
                        color: Theme.alpha(Theme.green, 0.08)
                        border.width: 1
                        border.color: Theme.alpha(Theme.green, 0.35)

                        ColumnLayout {
                            id: strCol
                            anchors { fill: parent; margins: 10 }
                            spacing: 4
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                Text {
                                    Layout.fillWidth: true
                                    wrapMode: Text.WordWrap
                                    text: "✔ " + modelData.title
                                    color: Theme.green
                                    font.pixelSize: Theme.fontMd
                                    font.bold: true
                                }
                                Text {
                                    text: modelData.category || ""
                                    color: Theme.textMuted
                                    font.pixelSize: Theme.fontXs
                                }
                            }
                            Text {
                                Layout.fillWidth: true
                                text: modelData.metric || ""
                                color: Theme.text
                                font.pixelSize: Theme.fontSm
                                font.bold: true
                            }
                            Text {
                                Layout.fillWidth: true
                                wrapMode: Text.WordWrap
                                text: modelData.explanation || ""
                                color: Theme.textDim
                                font.pixelSize: Theme.fontSm
                            }
                        }
                    }
                }
            }
        }

        // ---- Pontos Fracos, Erros Explicados, O Que Pensar e Como Treinar ----
        NeonCard {
            visible: root.hasGames
            Layout.fillWidth: true
            accent: Theme.red
            title: "Onde Melhorar — Erros Detectados, Explicação e Como Corrigir"
            icon: Icons.glyph("warn")
            headerExtras: Text {
                text: root.weaknesses.length + " ponto(s) de evolução"
                color: Theme.textMuted
                font.pixelSize: Theme.fontXs
            }

            Text {
                visible: root.weaknesses.length === 0
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: "Excelente! Nenhum gargalo crítico detectado acima das metas de referência para esta rota."
                color: Theme.green
                font.pixelSize: Theme.fontMd
            }

            Repeater {
                model: root.weaknesses
                delegate: Rectangle {
                    id: errCard
                    required property var modelData
                    readonly property color sevColor: modelData.severity === "danger" ? Theme.red : Theme.gold
                    Layout.fillWidth: true
                    implicitHeight: errCol.implicitHeight + 24
                    radius: 12
                    color: Theme.alpha(sevColor, 0.08)
                    border.width: 1
                    border.color: Theme.alpha(sevColor, 0.45)

                    ColumnLayout {
                        id: errCol
                        anchors { fill: parent; margins: 12 }
                        spacing: 8

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 10
                            Rectangle {
                                implicitWidth: catLbl.implicitWidth + 14
                                implicitHeight: 22
                                radius: 11
                                color: Theme.alpha(errCard.sevColor, 0.22)
                                border.width: 1
                                border.color: errCard.sevColor
                                Text {
                                    id: catLbl
                                    anchors.centerIn: parent
                                    text: (errCard.modelData.category || "").toUpperCase()
                                    color: errCard.sevColor
                                    font.pixelSize: Theme.fontXs
                                    font.bold: true
                                }
                            }
                            Text {
                                Layout.fillWidth: true
                                wrapMode: Text.WordWrap
                                text: errCard.modelData.title || ""
                                color: Theme.text
                                font.pixelSize: Theme.fontLg
                                font.bold: true
                            }
                        }

                        Text {
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            text: errCard.modelData.metricSummary || ""
                            color: errCard.sevColor
                            font.pixelSize: Theme.fontSm
                            font.bold: true
                        }

                        GridLayout {
                            Layout.fillWidth: true
                            columns: root.width > 920 ? 2 : 1
                            columnSpacing: 12
                            rowSpacing: 8

                            Rectangle {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                implicitHeight: b1.implicitHeight + 16
                                radius: 8
                                color: Theme.alpha(Theme.bg, 0.55)
                                ColumnLayout {
                                    id: b1
                                    anchors { fill: parent; margins: 8 }
                                    spacing: 3
                                    Text { text: "O erro detectado"; color: Theme.red; font.pixelSize: Theme.fontXs; font.bold: true }
                                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: errCard.modelData.whatIsHappening || ""; color: Theme.text; font.pixelSize: Theme.fontSm }
                                }
                            }
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                implicitHeight: b2.implicitHeight + 16
                                radius: 8
                                color: Theme.alpha(Theme.bg, 0.55)
                                ColumnLayout {
                                    id: b2
                                    anchors { fill: parent; margins: 8 }
                                    spacing: 3
                                    Text { text: "Por que isso acontece"; color: Theme.gold; font.pixelSize: Theme.fontXs; font.bold: true }
                                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: errCard.modelData.whyItHappens || ""; color: Theme.textDim; font.pixelSize: Theme.fontSm }
                                }
                            }
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                implicitHeight: b3.implicitHeight + 16
                                radius: 8
                                color: Theme.alpha(Theme.blue, 0.09)
                                border.width: 1
                                border.color: Theme.alpha(Theme.blue, 0.30)
                                ColumnLayout {
                                    id: b3
                                    anchors { fill: parent; margins: 8 }
                                    spacing: 3
                                    Text { text: "O que pensar na partida"; color: Theme.blue; font.pixelSize: Theme.fontXs; font.bold: true }
                                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: errCard.modelData.howToThink || ""; color: Theme.text; font.pixelSize: Theme.fontSm }
                                }
                            }
                            Rectangle {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                implicitHeight: b4.implicitHeight + 16
                                radius: 8
                                color: Theme.alpha(Theme.green, 0.09)
                                border.width: 1
                                border.color: Theme.alpha(Theme.green, 0.30)
                                ColumnLayout {
                                    id: b4
                                    anchors { fill: parent; margins: 8 }
                                    spacing: 3
                                    Text { text: "Como treinar na prática"; color: Theme.green; font.pixelSize: Theme.fontXs; font.bold: true }
                                    Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: errCard.modelData.howToTrain || ""; color: Theme.text; font.pixelSize: Theme.fontSm }
                                }
                            }
                        }
                    }
                }
            }
        }

        // ---- Solo vs. Em Equipe + Últimas Partidas do Atleta ----
        GridLayout {
            visible: root.hasGames
            Layout.fillWidth: true
            columns: root.width > 980 ? 2 : 1
            columnSpacing: 14
            rowSpacing: 14

            NeonCard {
                Layout.fillWidth: true
                Layout.fillHeight: true
                title: "Desempenho: Solo vs. Em Equipe"
                icon: Icons.glyph("history")

                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: 12
                    rowSpacing: 10

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: soloCol.implicitHeight + 20
                        radius: 10
                        color: Theme.alpha(Theme.bg, 0.55)
                        border.width: 1
                        border.color: Theme.border
                        ColumnLayout {
                            id: soloCol
                            anchors { fill: parent; margins: 10 }
                            spacing: 4
                            Text { text: "SOLO (" + ((root.svt.solo && root.svt.solo.games) || 0) + " jogos)"; color: Theme.blue; font.pixelSize: Theme.fontSm; font.bold: true }
                            Text { text: "Win Rate: " + Number((root.svt.solo && root.svt.solo.winRate) || 0).toFixed(1) + "%"; color: Theme.text; font.pixelSize: Theme.fontMd; font.bold: true }
                            Text { text: "KDA: " + Number((root.svt.solo && root.svt.solo.kda) || 0).toFixed(2) + " · Mortes: " + Number((root.svt.solo && root.svt.solo.deathsAvg) || 0).toFixed(1); color: Theme.textDim; font.pixelSize: Theme.fontXs }
                            Text { text: "CS/m: " + Number((root.svt.solo && root.svt.solo.csPerMin) || 0).toFixed(1) + " · Visão/m: " + Number((root.svt.solo && root.svt.solo.visionPerMin) || 0).toFixed(2); color: Theme.textDim; font.pixelSize: Theme.fontXs }
                        }
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: teamCol.implicitHeight + 20
                        radius: 10
                        color: Theme.alpha(Theme.accent, 0.10)
                        border.width: 1
                        border.color: Theme.alpha(Theme.accent, 0.45)
                        ColumnLayout {
                            id: teamCol
                            anchors { fill: parent; margins: 10 }
                            spacing: 4
                            Text { text: "EM EQUIPE (" + ((root.svt.team && root.svt.team.games) || 0) + " jogos)"; color: Theme.accent; font.pixelSize: Theme.fontSm; font.bold: true }
                            Text { text: "Win Rate: " + Number((root.svt.team && root.svt.team.winRate) || 0).toFixed(1) + "%"; color: Theme.text; font.pixelSize: Theme.fontMd; font.bold: true }
                            Text { text: "KDA: " + Number((root.svt.team && root.svt.team.kda) || 0).toFixed(2) + " · Mortes: " + Number((root.svt.team && root.svt.team.deathsAvg) || 0).toFixed(1); color: Theme.textDim; font.pixelSize: Theme.fontXs }
                            Text { text: "CS/m: " + Number((root.svt.team && root.svt.team.csPerMin) || 0).toFixed(1) + " · Visão/m: " + Number((root.svt.team && root.svt.team.visionPerMin) || 0).toFixed(2); color: Theme.textDim; font.pixelSize: Theme.fontXs }
                        }
                    }
                }
            }

            NeonCard {
                Layout.fillWidth: true
                Layout.fillHeight: true
                title: "Últimas Partidas do Atleta (Solo + Time)"
                icon: Icons.glyph("training")

                Repeater {
                    model: root.recentMatches
                    delegate: Rectangle {
                        required property var modelData
                        Layout.fillWidth: true
                        implicitHeight: 50
                        radius: 8
                        color: Theme.alpha(modelData.win ? Theme.green : Theme.red, 0.08)
                        border.width: 1
                        border.color: Theme.alpha(modelData.win ? Theme.green : Theme.red, 0.30)

                        RowLayout {
                            anchors { fill: parent; leftMargin: 8; rightMargin: 10 }
                            spacing: 10

                            ChampionIcon {
                                size: 32
                                source: modelData.championIcon || ""
                                championId: (modelData.championKey || "").toLowerCase()
                                name: modelData.championName || "?"
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                spacing: 1
                                Text {
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                    text: (modelData.championName || "?") + " · " + (modelData.kdaText || "")
                                          + " · " + (modelData.isTeam ? "Equipe" : "Solo")
                                          + (modelData.accountNick && modelData.accountNick !== root.prof.nick ? (" (" + modelData.accountNick + ")") : "")
                                    color: Theme.text
                                    font.pixelSize: Theme.fontSm
                                    font.bold: true
                                }
                                Text {
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                    text: (modelData.date || "") + " · " + (modelData.note || "")
                                    color: Theme.textDim
                                    font.pixelSize: Theme.fontXs
                                }
                            }
                            Text {
                                text: modelData.win ? "Vitória" : "Derrota"
                                color: modelData.win ? Theme.green : Theme.red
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
