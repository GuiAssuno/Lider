// Tela de Detalhe Completo da Partida: placar 5v5, objetivos, itens, spells, runas,
// vantagem de ouro por minuto, danos (campeões/estruturas/objetivos), cronologia de compras e ordem de skills.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Lider
import Lider.Core

ScrollPage {
    id: root
    margin: width < 980 ? 14 : 24
    readonly property bool stackTeams: width < 840
    readonly property var d: Matches.detail || ({})
    readonly property var teamsObj: d.teams || ({})
    readonly property var blueTeam: teamsObj["100"] || ({ objectives: ({}), bans: [], kills: 0, deaths: 0, assists: 0, totalGold: 0, win: false })
    readonly property var redTeam: teamsObj["200"] || ({ objectives: ({}), bans: [], kills: 0, deaths: 0, assists: 0, totalGold: 0, win: false })
    readonly property var allParticipants: d.participants || []
    readonly property var selPlayer: Matches.currentParticipant || ({})
    property int damageMode: 0   // 0 = Campeões, 1 = Estruturas, 2 = Objetivos

    readonly property var bluePlayers: {
        var out = []
        for (var i = 0; i < allParticipants.length; i++)
            if (allParticipants[i].side === 100) out.push({ p: allParticipants[i], globalIdx: i })
        return out
    }
    readonly property var redPlayers: {
        var out = []
        for (var i = 0; i < allParticipants.length; i++)
            if (allParticipants[i].side === 200) out.push({ p: allParticipants[i], globalIdx: i })
        return out
    }

    function fmtK(v) {
        var n = Number(v) || 0
        return n >= 1000 ? (n / 1000).toFixed(1) + "k" : String(n)
    }

    function itemUrl(items, slot) {
        if (!items || slot < 0 || slot >= items.length || !items[slot]) return ""
        return items[slot].iconUrl || ""
    }

    function objectivesText(obj, compact) {
        var o = obj || ({})
        return "♜ " + (o.towers || 0)
             + "  ◆ " + (o.inhibitors || 0)
             + "  ♛ " + (o.barons || 0)
             + "  ✦ " + (o.dragons || 0)
             + "  ⚔ " + (o.voidgrubs || 0) + (compact ? "" : " vastilarvas")
    }

    function damageOf(p) {
        if (!p) return 0
        if (root.damageMode === 1) return Number(p.damageToStructures || 0)
        if (root.damageMode === 2) return Number(p.damageToObjectives || 0)
        return Number(p.damageToChampions || 0)
    }

    readonly property real maxDamage: {
        var m = 1
        for (var i = 0; i < allParticipants.length; i++) {
            var val = damageOf(allParticipants[i])
            if (val > m) m = val
        }
        return m
    }

    // Ícone pequeno de item/feitiço/runa com slot vazio escuro quando sem URL
    component MiniIcon: Rectangle {
        property string url: ""
        property string fallback: ""
        property int box: 28
        property int rad: 5
        width: box; height: box; radius: rad
        color: Theme.alpha(Theme.bg, 0.8)
        border.width: 1
        border.color: Theme.alpha(Theme.border, 0.8)
        clip: true
        Image {
            id: im
            anchors.fill: parent
            anchors.margins: 1
            source: parent.url
            asynchronous: true
            fillMode: Image.PreserveAspectCrop
            sourceSize: Qt.size(parent.box * 2, parent.box * 2)
        }
        Text {
            anchors.centerIn: parent
            visible: im.status !== Image.Ready && parent.fallback !== ""
            text: parent.fallback
            color: Theme.textMuted
            font.pixelSize: Math.max(9, parent.box * 0.42)
            font.bold: true
        }
    }

    // Linha de jogador (usada nos dois lados do placar 5v5, responsiva e sem transbordar)
    component PlayerRow: Rectangle {
        id: prow
        property var p: ({})
        property int globalIdx: 0
        property bool mirrored: false
        property string laneTag: ""
        readonly property bool isSelected: Matches.selectedParticipant === globalIdx
        readonly property bool compact: prow.width > 0 && prow.width < 440
        readonly property int champBox: compact ? 38 : 42
        readonly property int spellBox: compact ? 18 : 20
        readonly property int itemBox: compact ? 21 : 25
        readonly property int trinketBox: compact ? 19 : 22

        Layout.fillWidth: true
        Layout.preferredWidth: 1
        Layout.minimumWidth: 0
        implicitHeight: 70
        radius: 9
        clip: true
        color: isSelected
               ? Theme.alpha(Theme.accent, 0.20)
               : (p.isTeamMember ? Theme.alpha(Theme.gold, 0.10) : Theme.alpha(Theme.bg, 0.42))
        border.width: isSelected || p.isTeamMember ? 1 : 0
        border.color: isSelected ? Theme.accent : Theme.alpha(Theme.gold, 0.55)

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: prow.compact ? 6 : 8
            anchors.rightMargin: prow.compact ? 6 : 8
            spacing: prow.compact ? 5 : 7
            layoutDirection: prow.mirrored ? Qt.RightToLeft : Qt.LeftToRight

            // Retrato do campeão + nível
            Item {
                Layout.preferredWidth: prow.champBox
                Layout.preferredHeight: prow.champBox
                ChampionIcon {
                    anchors.fill: parent
                    size: prow.champBox
                    source: prow.p.championIcon || ""
                    championId: (prow.p.championKey || "").toLowerCase()
                    name: prow.p.championName || "?"
                }
                Rectangle {
                    anchors.right: parent.right; anchors.bottom: parent.bottom
                    width: 17; height: 15; radius: 4
                    color: Theme.bg; border.width: 1; border.color: Theme.borderHi
                    Text { anchors.centerIn: parent; text: prow.p.level || 1; color: Theme.text; font.pixelSize: 9; font.bold: true }
                }
            }

            // Spells (2) + Runas (2)
            GridLayout {
                columns: 2; columnSpacing: 2; rowSpacing: 2
                MiniIcon { box: prow.spellBox; rad: 4; url: (prow.p.spells && prow.p.spells[0]) ? prow.p.spells[0].iconUrl : ""; fallback: "D" }
                MiniIcon { box: prow.spellBox; rad: 9; url: prow.p.runes ? prow.p.runes.keystoneIcon : ""; fallback: "R" }
                MiniIcon { box: prow.spellBox; rad: 4; url: (prow.p.spells && prow.p.spells[1]) ? prow.p.spells[1].iconUrl : ""; fallback: "F" }
                MiniIcon { box: prow.spellBox; rad: 9; url: prow.p.runes ? prow.p.runes.subStyleIcon : ""; fallback: "r" }
            }

            // Nick#Tag + Elo + Party empilhados para nunca invadir runas ou KDA
            ColumnLayout {
                id: identityCol
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 1

                Text {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    elide: Text.ElideRight
                    horizontalAlignment: prow.mirrored ? Text.AlignRight : Text.AlignLeft
                    text: prow.p.displayName || prow.p.nick || "?"
                    color: prow.p.isTeamMember ? Theme.gold : Theme.text
                    font.pixelSize: Theme.fontSm
                    font.bold: true
                }
                Text {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    elide: Text.ElideRight
                    horizontalAlignment: prow.mirrored ? Text.AlignRight : Text.AlignLeft
                    text: (prow.laneTag !== "" ? (prow.laneTag + " · ") : "") + (prow.p.elo || "Sem liga")
                    color: Theme.textDim
                    font.pixelSize: Theme.fontXs
                }
                Rectangle {
                    visible: (prow.p.partyId || 0) > 0
                    Layout.alignment: prow.mirrored ? Qt.AlignRight : Qt.AlignLeft
                    Layout.maximumWidth: identityCol.width
                    implicitWidth: Math.min(Math.max(40, identityCol.width), partyTxt.implicitWidth + 10)
                    implicitHeight: 15
                    radius: 7
                    clip: true
                    color: prow.p.partyId === 1 ? Theme.alpha(Theme.gold, 0.22) : Theme.alpha(Theme.blue, 0.22)
                    border.width: 1
                    border.color: prow.p.partyId === 1 ? Theme.gold : Theme.blue
                    Text {
                        id: partyTxt
                        anchors.centerIn: parent
                        width: Math.min(implicitWidth, Math.max(24, parent.width - 8))
                        elide: Text.ElideRight
                        horizontalAlignment: Text.AlignHCenter
                        text: prow.p.partyId === 1
                              ? (prow.compact ? "G1 · Time" : "Grupo 1 · Time")
                              : ((prow.compact ? "G" : "Grupo ") + prow.p.partyId)
                        color: prow.p.partyId === 1 ? Theme.gold : Theme.blue
                        font.pixelSize: 9
                        font.bold: true
                    }
                }
            }

            // K/D/A + CS + Ouro + KP% + Visão
            ColumnLayout {
                Layout.preferredWidth: prow.compact ? 96 : 118
                Layout.minimumWidth: prow.compact ? 84 : 100
                spacing: 1
                Text {
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    horizontalAlignment: Text.AlignHCenter
                    text: (prow.p.kills || 0) + " / " + (prow.p.deaths || 0) + " / " + (prow.p.assists || 0)
                    color: Theme.text
                    font.pixelSize: prow.compact ? Theme.fontSm : Theme.fontMd
                    font.bold: true
                }
                Text {
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    horizontalAlignment: Text.AlignHCenter
                    text: (prow.p.cs || 0) + " CS · " + root.fmtK(prow.p.gold) + (prow.compact ? "" : " ouro")
                    color: Theme.textDim
                    font.pixelSize: Theme.fontXs
                }
                Text {
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                    horizontalAlignment: Text.AlignHCenter
                    text: (prow.p.killParticipation || 0) + "% KP · Vis: " + (prow.p.visionScore || 0)
                    color: Theme.textMuted
                    font.pixelSize: 10
                }
            }

            // 6 itens em 2 linhas (3 em cima + 3 embaixo) + amuleto (trinket) ao lado
            RowLayout {
                Layout.alignment: Qt.AlignVCenter
                spacing: 3
                layoutDirection: prow.mirrored ? Qt.RightToLeft : Qt.LeftToRight

                GridLayout {
                    columns: 3
                    columnSpacing: 3
                    rowSpacing: 3
                    layoutDirection: prow.mirrored ? Qt.RightToLeft : Qt.LeftToRight
                    Repeater {
                        model: 6
                        delegate: MiniIcon {
                            required property int index
                            box: prow.itemBox
                            rad: 4
                            url: root.itemUrl(prow.p.items, index)
                        }
                    }
                }

                MiniIcon {
                    Layout.alignment: Qt.AlignVCenter
                    box: prow.trinketBox
                    rad: Math.round(prow.trinketBox / 2)
                    url: root.itemUrl(prow.p.items, 6)
                }
            }
        }

        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: Matches.selectParticipant(prow.globalIdx)
        }
    }

    // ---- Cabeçalho superior ----
    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        NeonButton {
            compact: root.width < 920
            text: root.width < 760 ? "Voltar" : "Voltar ao histórico"
            glyph: Icons.glyph("back")
            variant: "ghost"
            onClicked: Matches.closeMatch()
        }
        ColumnLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: 2
            Text {
                Layout.fillWidth: true
                elide: Text.ElideRight
                text: (root.d.queueName || "Partida") + "  ·  (" + (root.d.duration || "00:00") + ")"
                color: Theme.text; font.pixelSize: root.width < 820 ? Theme.fontLg : Theme.fontXl; font.bold: true
            }
            Text {
                Layout.fillWidth: true
                elide: Text.ElideRight
                text: (root.d.date || "") + (root.d.patch ? ("  ·  Patch " + root.d.patch) : "") + "  ·  ID " + (root.d.id || "")
                color: Theme.textMuted; font.pixelSize: Theme.fontSm
            }
        }
        Rectangle {
            implicitWidth: resBadge.implicitWidth + 20; implicitHeight: 32; radius: 16
            color: root.d.win ? Theme.alpha(Theme.green, 0.2) : Theme.alpha(Theme.red, 0.2)
            border.width: 1; border.color: root.d.win ? Theme.green : Theme.red
            Text {
                id: resBadge; anchors.centerIn: parent
                text: root.d.win ? "VITÓRIA DO TIME" : "DERROTA DO TIME"
                color: root.d.win ? Theme.green : Theme.red
                font.pixelSize: Theme.fontXs; font.bold: true
            }
        }
    }

    // ---- Placar Geral + Objetivos + 5v5 + Bans ----
    NeonCard {
        Layout.fillWidth: true
        accent: root.d.win ? Theme.green : Theme.red

        // Barra superior responsiva: placar e objetivos de cada lado
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 6

            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                Text {
                    Layout.fillWidth: root.width < 1080
                    Layout.minimumWidth: 0
                    elide: Text.ElideRight
                    text: (root.blueTeam.win ? "Vitória  " : "Derrota  ")
                          + root.blueTeam.kills + " / " + root.blueTeam.deaths + " / " + root.blueTeam.assists
                          + "  ·  " + root.fmtK(root.blueTeam.totalGold) + " ouro"
                    color: Theme.blue; font.pixelSize: Theme.fontMd; font.bold: true
                }

                Item { visible: root.width >= 1080; Layout.fillWidth: true }

                RowLayout {
                    visible: root.width >= 1080
                    spacing: 10
                    Text { text: root.objectivesText(root.blueTeam.objectives, root.width < 1220); color: Theme.textDim; font.pixelSize: Theme.fontSm }
                    Text { text: "|"; color: Theme.borderHi; font.pixelSize: Theme.fontMd }
                    Text { text: root.objectivesText(root.redTeam.objectives, root.width < 1220); color: Theme.textDim; font.pixelSize: Theme.fontSm }
                }

                Item { visible: root.width >= 1080; Layout.fillWidth: true }

                Text {
                    Layout.fillWidth: root.width < 1080
                    Layout.minimumWidth: 0
                    elide: Text.ElideRight
                    horizontalAlignment: Text.AlignRight
                    text: root.fmtK(root.redTeam.totalGold) + " ouro  ·  "
                          + root.redTeam.kills + " / " + root.redTeam.deaths + " / " + root.redTeam.assists
                          + (root.redTeam.win ? "  Vitória" : "  Derrota")
                    color: Theme.red; font.pixelSize: Theme.fontMd; font.bold: true
                }
            }

            // Linha extra de objetivos quando a janela estiver mais estreita
            RowLayout {
                visible: root.width < 1080
                Layout.fillWidth: true
                spacing: 8
                Text {
                    Layout.fillWidth: true; Layout.minimumWidth: 0; elide: Text.ElideRight
                    text: root.objectivesText(root.blueTeam.objectives, true)
                    color: Theme.textDim; font.pixelSize: Theme.fontXs
                }
                Text { text: "|"; color: Theme.borderHi; font.pixelSize: Theme.fontSm }
                Text {
                    Layout.fillWidth: true; Layout.minimumWidth: 0; elide: Text.ElideRight
                    horizontalAlignment: Text.AlignRight
                    text: root.objectivesText(root.redTeam.objectives, true)
                    color: Theme.textDim; font.pixelSize: Theme.fontXs
                }
            }
        }

        // Cabeçalhos TIME AZUL x TIME VERMELHO (modo lado a lado)
        RowLayout {
            visible: !root.stackTeams
            Layout.fillWidth: true
            spacing: 8
            Text { text: "TIME AZUL" + (root.d.allySide === 100 ? " (SEU TIME)" : ""); color: Theme.blue; font.pixelSize: Theme.fontXs; font.bold: true }
            Item { Layout.fillWidth: true }
            Text {
                visible: root.width >= 960
                text: "Clique em um jogador para ver compras e habilidades abaixo"
                color: Theme.textMuted; font.pixelSize: Theme.fontXs
            }
            Item { Layout.fillWidth: true }
            Text { text: "TIME VERMELHO" + (root.d.allySide === 200 ? " (SEU TIME)" : ""); color: Theme.red; font.pixelSize: Theme.fontXs; font.bold: true }
        }

        // Modo amplo (>= 840px): linhas 5v5 pareadas por rota, 50%/50% estritos
        Repeater {
            model: root.stackTeams ? 0 : Math.max(root.bluePlayers.length, root.redPlayers.length)
            delegate: RowLayout {
                id: pairRow
                required property int index
                Layout.fillWidth: true
                spacing: 6
                readonly property var bp: root.bluePlayers[index] || null
                readonly property var rp: root.redPlayers[index] || null

                PlayerRow {
                    visible: pairRow.bp !== null
                    p: pairRow.bp ? pairRow.bp.p : ({})
                    globalIdx: pairRow.bp ? pairRow.bp.globalIdx : 0
                    mirrored: false
                }
                Rectangle {
                    Layout.preferredWidth: root.width < 980 ? 34 : 42
                    Layout.preferredHeight: 24
                    radius: 6
                    color: Theme.alpha(Theme.surfaceHi, 0.9)
                    border.width: 1
                    border.color: Theme.border
                    Text {
                        anchors.centerIn: parent
                        text: pairRow.bp ? (pairRow.bp.p.lane || "") : ""
                        color: Theme.textMuted; font.pixelSize: 9; font.bold: true
                    }
                }
                PlayerRow {
                    visible: pairRow.rp !== null
                    p: pairRow.rp ? pairRow.rp.p : ({})
                    globalIdx: pairRow.rp ? pairRow.rp.globalIdx : 0
                    mirrored: true
                }
            }
        }

        // Modo compacto (< 840px): empilha Time Azul acima do Time Vermelho sem esmagar colunas
        ColumnLayout {
            visible: root.stackTeams
            Layout.fillWidth: true
            spacing: 6

            Text { text: "TIME AZUL" + (root.d.allySide === 100 ? " (SEU TIME)" : ""); color: Theme.blue; font.pixelSize: Theme.fontXs; font.bold: true }
            Repeater {
                model: root.stackTeams ? root.bluePlayers : []
                delegate: PlayerRow {
                    required property var modelData
                    p: modelData.p
                    globalIdx: modelData.globalIdx
                    laneTag: modelData.p.lane || ""
                    mirrored: false
                }
            }

            Text { Layout.topMargin: 6; text: "TIME VERMELHO" + (root.d.allySide === 200 ? " (SEU TIME)" : ""); color: Theme.red; font.pixelSize: Theme.fontXs; font.bold: true }
            Repeater {
                model: root.stackTeams ? root.redPlayers : []
                delegate: PlayerRow {
                    required property var modelData
                    p: modelData.p
                    globalIdx: modelData.globalIdx
                    laneTag: modelData.p.lane || ""
                    mirrored: false
                }
            }
        }

        // Banimentos dos dois lados
        GridLayout {
            Layout.fillWidth: true
            Layout.topMargin: 4
            columns: root.width < 720 ? 1 : 2
            columnSpacing: 16
            rowSpacing: 8

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Text { text: "Banimentos:"; color: Theme.textMuted; font.pixelSize: Theme.fontSm }
                Row {
                    spacing: 5
                    Repeater {
                        model: root.blueTeam.bans || []
                        delegate: MiniIcon { required property var modelData; box: 26; rad: 13; url: modelData.iconUrl || ""; fallback: "✕" }
                    }
                }
                Item { Layout.fillWidth: true }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Item { visible: root.width >= 720; Layout.fillWidth: true }
                Text { text: "Banimentos:"; color: Theme.textMuted; font.pixelSize: Theme.fontSm }
                Row {
                    spacing: 5
                    Repeater {
                        model: root.redTeam.bans || []
                        delegate: MiniIcon { required property var modelData; box: 26; rad: 13; url: modelData.iconUrl || ""; fallback: "✕" }
                    }
                }
            }
        }
    }

    // ---- Gráficos: Vantagem de Ouro por Minuto + Dano (Campeões / Estruturas / Objetivos) ----
    GridLayout {
        Layout.fillWidth: true
        columns: root.width > 1040 ? 2 : 1
        columnSpacing: 14; rowSpacing: 14

        NeonCard {
            Layout.fillWidth: true; Layout.fillHeight: true
            title: "Vantagem de Ouro por Minuto"
            icon: Icons.glyph("up")
            headerExtras: Text { text: "Azul (+) vs Vermelho (-)"; color: Theme.textMuted; font.pixelSize: Theme.fontXs }
            GoldAdvantageChart {
                Layout.fillWidth: true
                Layout.preferredHeight: 220
                values: root.d.goldDiffSeries || []
            }
        }

        NeonCard {
            id: dmgCard
            Layout.fillWidth: true; Layout.fillHeight: true
            title: "Dano Causado"
            icon: Icons.glyph("kills")
            headerExtras: NeonTabBar {
                model: ["Campeões", "Estruturas", "Objetivos"]
                currentIndex: root.damageMode
                onActivated: i => root.damageMode = i
            }

            RowLayout {
                id: dmgRow
                Layout.fillWidth: true
                Layout.preferredHeight: 220
                spacing: dmgRow.width < 420 ? 4 : 8
                Repeater {
                    model: root.allParticipants
                    delegate: ColumnLayout {
                        required property var modelData
                        required property int index
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        Layout.fillHeight: true
                        spacing: 4
                        readonly property real val: root.damageOf(modelData)
                        readonly property color barCol: modelData.side === 100 ? Theme.blue : Theme.red
                        readonly property int colIconSz: Math.max(20, Math.min(28, Math.floor((dmgRow.width - 72) / 10)))

                        Item { Layout.fillHeight: true }
                        Text {
                            Layout.alignment: Qt.AlignHCenter
                            text: root.fmtK(val)
                            color: Theme.textDim
                            font.pixelSize: 10
                        }
                        Rectangle {
                            Layout.alignment: Qt.AlignHCenter
                            Layout.preferredWidth: colIconSz
                            Layout.preferredHeight: Math.max(4, 140 * (val / root.maxDamage))
                            radius: 5
                            color: Theme.alpha(barCol, 0.55)
                            border.width: 1
                            border.color: barCol
                        }
                        MiniIcon {
                            Layout.alignment: Qt.AlignHCenter
                            box: colIconSz; rad: 6
                            url: modelData.championIcon || ""
                            fallback: (modelData.championName || "?").substring(0, 2)
                        }
                    }
                }
            }
        }
    }

    // ---- Seletor rápido de jogador + Cronologia de Compras + Ordem das Habilidades ----
    NeonCard {
        Layout.fillWidth: true
        title: "Build e Progressão — " + (root.selPlayer.displayName || root.selPlayer.nick || "")
               + (root.selPlayer.championName ? (" (" + root.selPlayer.championName + ")") : "")
        icon: Icons.glyph("compose")

        // Pílulas dos 10 jogadores para alternar rapidamente
        Flow {
            Layout.fillWidth: true
            spacing: 6
            Repeater {
                model: root.allParticipants
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    readonly property bool active: Matches.selectedParticipant === index
                    implicitWidth: pillRow.implicitWidth + 14
                    implicitHeight: 30
                    radius: 15
                    color: active ? Theme.accentStrong : Theme.alpha(Theme.bg, 0.65)
                    border.width: 1
                    border.color: active ? Theme.accent : (modelData.side === 100 ? Theme.alpha(Theme.blue, 0.45) : Theme.alpha(Theme.red, 0.45))
                    RowLayout {
                        id: pillRow; anchors.centerIn: parent; spacing: 6
                        MiniIcon { box: 20; rad: 10; url: modelData.championIcon || ""; fallback: "?" }
                        Text { text: modelData.nick || "?"; color: active ? Theme.text : Theme.textDim; font.pixelSize: Theme.fontXs; font.bold: active }
                    }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: Matches.selectParticipant(index) }
                }
            }
        }

        // 1) Cronologia de compras (estilo linha do tempo horizontal empilhada)
        Text { text: "ITENS — CRONOLOGIA DE COMPRAS"; color: Theme.textMuted; font.pixelSize: Theme.fontXs; font.bold: true }
        Flickable {
            Layout.fillWidth: true
            Layout.preferredHeight: 150
            contentWidth: Math.max(width, timelineRow.implicitWidth + 24)
            contentHeight: height
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AsNeeded }

            // Linha guia horizontal
            Rectangle {
                x: 8
                y: parent.height - 34
                width: Math.max(parent.width - 16, timelineRow.implicitWidth)
                height: 2
                color: Theme.borderHi
            }

            Row {
                id: timelineRow
                x: 12
                height: parent.height - 8
                spacing: 22
                Repeater {
                    model: root.selPlayer.itemTimeline || []
                    delegate: Column {
                        required property var modelData
                        width: 40
                        anchors.bottom: parent.bottom
                        spacing: 4

                        // Pilha vertical de itens comprados nesse instante
                        Column {
                            anchors.horizontalCenter: parent.horizontalCenter
                            spacing: 3
                            Repeater {
                                model: (modelData.items || []).slice(0, 3)
                                delegate: MiniIcon {
                                    required property var modelData
                                    box: 30; rad: 6
                                    url: modelData.iconUrl || ""
                                    fallback: "?"
                                }
                            }
                        }
                        Rectangle {
                            anchors.horizontalCenter: parent.horizontalCenter
                            width: 8; height: 8; radius: 4
                            color: Theme.blue
                        }
                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            text: modelData.timeLabel || "00:00"
                            color: Theme.textDim
                            font.pixelSize: Theme.fontXs
                        }
                    }
                }
            }

            Text {
                anchors.centerIn: parent
                visible: (root.selPlayer.itemTimeline || []).length === 0
                text: "Sem dados de linha do tempo de compras nesta partida."
                color: Theme.textMuted; font.pixelSize: Theme.fontSm
            }
        }

        // 2) Ordem das Habilidades (grade Q/W/E/R x níveis 1..18, responsiva com rolagem se estreito)
        Text { Layout.topMargin: 6; text: "ORDEM DAS HABILIDADES"; color: Theme.textMuted; font.pixelSize: Theme.fontXs; font.bold: true }
        Flickable {
            id: skillFlick
            Layout.fillWidth: true
            Layout.preferredHeight: skillGridCol.implicitHeight + 6
            contentWidth: Math.max(width, skillGridCol.implicitWidth)
            contentHeight: skillGridCol.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AsNeeded }

            readonly property int labelW: skillFlick.width < 680 ? 115 : 150
            readonly property int cellSz: Math.max(24, Math.min(30, Math.floor((skillFlick.width - labelW - 18 * 4 - 8) / 18)))

            ColumnLayout {
                id: skillGridCol
                spacing: 5
                readonly property var skills: root.selPlayer.skillOrder || []
                readonly property var abList: root.selPlayer.abilities && root.selPlayer.abilities.length === 4
                                              ? root.selPlayer.abilities
                                              : [{ slot: "Q", name: "Q", iconUrl: "" },
                                                 { slot: "W", name: "W", iconUrl: "" },
                                                 { slot: "E", name: "E", iconUrl: "" },
                                                 { slot: "R", name: "R", iconUrl: "" }]

                // Cabeçalho de níveis 1..18
                RowLayout {
                    spacing: 4
                    Item { Layout.preferredWidth: skillFlick.labelW; Layout.preferredHeight: 20 }
                    Repeater {
                        model: 18
                        delegate: Text {
                            required property int index
                            Layout.preferredWidth: skillFlick.cellSz
                            horizontalAlignment: Text.AlignHCenter
                            text: String(index + 1)
                            color: Theme.textMuted
                            font.pixelSize: Theme.fontXs
                            font.bold: true
                        }
                    }
                }

                // 4 linhas: Q, W, E, R
                Repeater {
                    model: skillGridCol.abList
                    delegate: RowLayout {
                        id: srow
                        required property var modelData
                        spacing: 4
                        RowLayout {
                            Layout.preferredWidth: skillFlick.labelW
                            spacing: 6
                            MiniIcon { box: skillFlick.cellSz; rad: 6; url: srow.modelData.iconUrl || ""; fallback: srow.modelData.slot }
                            Text {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                elide: Text.ElideRight
                                text: srow.modelData.slot + " · " + (srow.modelData.name || srow.modelData.slot)
                                color: Theme.textDim
                                font.pixelSize: Theme.fontXs
                            }
                        }
                        Repeater {
                            model: 18
                            delegate: Rectangle {
                                required property int index
                                readonly property var skList: root.selPlayer.skillOrder || []
                                readonly property bool active: index < skList.length && skList[index] === srow.modelData.slot
                                Layout.preferredWidth: skillFlick.cellSz
                                Layout.preferredHeight: skillFlick.cellSz
                                radius: 5
                                color: active ? Theme.blue : Theme.alpha(Theme.bg, 0.65)
                                border.width: 1
                                border.color: active ? Theme.blue : Theme.border
                                Text {
                                    anchors.centerIn: parent
                                    visible: parent.active
                                    text: srow.modelData.slot
                                    color: "#0B0E18"
                                    font.pixelSize: Theme.fontSm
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
