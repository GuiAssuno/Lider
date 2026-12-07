// Cadastro e unificação de múltiplas contas Riot de um mesmo atleta (Conta Principal + Contas Secundárias).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Lider
import Lider.Core

NeonPopup {
    id: root
    dialogWidth: 620
    title: "Contas do Atleta"

    property string teamId: ""
    property string originalPlayerId: ""
    property string primaryId: ""
    property string primaryIconUrl: ""
    property string primaryRank: ""
    property string roleLabel: ""
    property bool draftMode: false
    property var draftCallback: null
    property string errorText: ""
    property bool _loadingMember: false

    ListModel { id: altModel }

    function _loadMember(member) {
        _loadingMember = true
        errorText = ""
        originalPlayerId = member.id || ""
        primaryId = member.id || ""
        primaryIconUrl = member.iconUrl || ""
        primaryRank = member.rank || ""
        roleLabel = member.role || ""
        primaryNickField.text = member.nick || ""
        primaryTagField.text = member.tag || ""

        altModel.clear()
        var alts = member.altAccounts || []
        for (var i = 0; i < alts.length; i++) {
            var a = alts[i]
            altModel.append({
                accId: a.id || "",
                nick: a.nick || "",
                tag: a.tag || "",
                iconUrl: a.iconUrl || "",
                rank: a.rank || ""
            })
        }
        _loadingMember = false
    }

    function openForTeamAthlete(tid, member) {
        teamId = tid || ""
        draftMode = false
        draftCallback = null
        title = "Contas de " + (member.nick || "Atleta")
        _loadMember(member || ({}))
        open()
    }

    function openDraft(member, callbackFn) {
        teamId = ""
        draftMode = true
        draftCallback = callbackFn
        title = "Combinar contas do jogador"
        _loadMember(member || ({}))
        open()
    }

    function promoteToPrimary(idx) {
        if (idx < 0 || idx >= altModel.count) return
        var chosen = altModel.get(idx)
        var chosenId = chosen.accId || ""
        var chosenNick = (chosen.nick || "").trim()
        var chosenTag = (chosen.tag || "").trim()
        var chosenIcon = chosen.iconUrl || ""
        var chosenRank = chosen.rank || ""

        if (chosenNick === "" || chosenTag === "") {
            root.errorText = "Preencha o Nick e a Tag desta conta antes de marcá-la como principal."
            return
        }

        var prevId = root.primaryId
        var prevNick = primaryNickField.text.trim()
        var prevTag = primaryTagField.text.trim()
        var prevIcon = root.primaryIconUrl
        var prevRank = root.primaryRank

        altModel.remove(idx)
        if (prevNick !== "" || prevTag !== "") {
            altModel.insert(0, {
                accId: prevId,
                nick: prevNick,
                tag: prevTag,
                iconUrl: prevIcon,
                rank: prevRank
            })
        }

        _loadingMember = true
        root.primaryId = chosenId
        root.primaryIconUrl = chosenIcon
        root.primaryRank = chosenRank
        primaryNickField.text = chosenNick
        primaryTagField.text = chosenTag
        root.errorText = ""
        _loadingMember = false
    }

    function buildPayload() {
        var pNick = primaryNickField.text.trim()
        var pTag = primaryTagField.text.trim().replace(/^#/, "")
        if (pNick === "" || pTag === "") {
            root.errorText = "Informe o Nick e a Tag da conta principal."
            return null
        }

        var alts = []
        var seen = {}
        seen[(pNick + "#" + pTag).toLowerCase()] = true

        for (var i = 0; i < altModel.count; i++) {
            var item = altModel.get(i)
            var n = (item.nick || "").trim()
            var t = (item.tag || "").trim().replace(/^#/, "")
            if (n === "" && t === "")
                continue
            if (n === "" || t === "") {
                root.errorText = "Preencha Nick e Tag em todas as contas secundárias adicionadas."
                return null
            }
            var k = (n + "#" + t).toLowerCase()
            if (seen[k])
                continue
            seen[k] = true
            alts.push({
                id: item.accId || "",
                nick: n,
                tag: t,
                iconUrl: item.iconUrl || "",
                rank: item.rank || ""
            })
        }

        return {
            primary: {
                id: root.primaryId,
                nick: pNick,
                tag: pTag,
                iconUrl: root.primaryIconUrl,
                rank: root.primaryRank
            },
            altAccounts: alts
        }
    }

    Text {
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
        color: Theme.textDim
        font.pixelSize: Theme.fontSm
        text: "Vincule todas as contas deste jogador a um único atleta. As estatísticas, campeões e grupos (Duo, Trio, Quarteto e Quinteto) serão combinados e exibidos sempre com o nick da Conta Principal."
    }

    // ---- Bloco da Conta Principal (Original) ----
    Rectangle {
        Layout.fillWidth: true
        implicitHeight: primaryCol.implicitHeight + 24
        radius: 12
        color: Theme.alpha(Theme.gold, 0.08)
        border.width: 1
        border.color: Theme.alpha(Theme.gold, 0.55)

        ColumnLayout {
            id: primaryCol
            anchors { fill: parent; margins: 12 }
            spacing: 10

            RowLayout {
                Layout.fillWidth: true
                spacing: 8

                Rectangle {
                    implicitWidth: badgeTxt.implicitWidth + 16
                    implicitHeight: 22
                    radius: 11
                    color: Theme.alpha(Theme.gold, 0.20)
                    border.width: 1
                    border.color: Theme.gold
                    Text {
                        id: badgeTxt
                        anchors.centerIn: parent
                        text: Icons.glyph("goals") + " CONTA PRINCIPAL (ORIGINAL)"
                        color: Theme.gold
                        font.pixelSize: Theme.fontXs
                        font.bold: true
                    }
                }

                Item { Layout.fillWidth: true }

                Text {
                    visible: root.roleLabel !== ""
                    text: root.roleLabel + (root.primaryRank !== "" ? (" · " + root.primaryRank) : "")
                    color: Theme.textMuted
                    font.pixelSize: Theme.fontXs
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 10

                Avatar {
                    size: 38
                    text: primaryNickField.text || "?"
                    source: root.primaryIconUrl || ""
                    ring: Theme.gold
                }

                NeonTextField {
                    id: primaryNickField
                    Layout.fillWidth: true
                    placeholder: "Nick da conta principal"
                    onTextChanged: {
                        if (!root._loadingMember) {
                            root.primaryId = ""
                            root.primaryIconUrl = ""
                        }
                    }
                }

                NeonTextField {
                    id: primaryTagField
                    Layout.preferredWidth: 115
                    placeholder: "Tag (ex: BR1)"
                    onTextChanged: {
                        if (!root._loadingMember) {
                            root.primaryId = ""
                            root.primaryIconUrl = ""
                        }
                    }
                }
            }
        }
    }

    // ---- Cabeçalho das Contas Secundárias ----
    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        Text {
            text: "Outras contas deste atleta (" + altModel.count + ")"
            color: Theme.text
            font.pixelSize: Theme.fontMd
            font.bold: true
        }
        Item { Layout.fillWidth: true }
        NeonButton {
            compact: true
            text: "Adicionar conta"
            glyph: Icons.glyph("add")
            variant: "ghost"
            onClicked: {
                root.errorText = ""
                altModel.append({ accId: "", nick: "", tag: "", iconUrl: "", rank: "" })
            }
        }
    }

    Rectangle {
        visible: altModel.count === 0
        Layout.fillWidth: true
        implicitHeight: 52
        radius: 10
        color: Theme.alpha(Theme.bg, 0.45)
        border.width: 1
        border.color: Theme.border

        Text {
            anchors.centerIn: parent
            width: parent.width - 24
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            text: "Nenhuma conta secundária vinculada. Clique em \"+ Adicionar conta\" para combinar outras contas deste atleta."
            color: Theme.textMuted
            font.pixelSize: Theme.fontXs
        }
    }

    ListView {
        id: altList
        visible: altModel.count > 0
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(contentHeight, 210)
        clip: true
        spacing: 8
        model: altModel
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        delegate: RowLayout {
            id: arow
            required property int index
            required property string accId
            required property string nick
            required property string tag
            required property string iconUrl
            required property string rank
            width: altList.width
            spacing: 8

            Avatar {
                size: 32
                text: arow.nick || "?"
                source: arow.iconUrl || ""
                ring: Theme.accent
            }

            NeonTextField {
                Layout.fillWidth: true
                placeholder: "Nick secundário"
                text: arow.nick
                onTextChanged: {
                    if (text !== arow.nick) {
                        altModel.setProperty(arow.index, "nick", text)
                        altModel.setProperty(arow.index, "accId", "")
                        altModel.setProperty(arow.index, "iconUrl", "")
                    }
                }
            }

            NeonTextField {
                Layout.preferredWidth: 105
                placeholder: "Tag"
                text: arow.tag
                onTextChanged: {
                    if (text !== arow.tag) {
                        altModel.setProperty(arow.index, "tag", text)
                        altModel.setProperty(arow.index, "accId", "")
                        altModel.setProperty(arow.index, "iconUrl", "")
                    }
                }
            }

            NeonButton {
                compact: true
                variant: "ghost"
                glyph: Icons.glyph("goals")
                text: "Principal"
                onClicked: root.promoteToPrimary(arow.index)
            }

            Rectangle {
                Layout.preferredWidth: 28
                Layout.preferredHeight: 28
                radius: 7
                color: delMa.containsMouse ? Theme.alpha(Theme.red, 0.18) : "transparent"
                Text {
                    anchors.centerIn: parent
                    text: Icons.glyph("close")
                    color: Theme.red
                    font.pixelSize: 15
                }
                MouseArea {
                    id: delMa
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: altModel.remove(arow.index)
                }
            }
        }
    }

    Text {
        visible: root.errorText !== ""
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
        text: root.errorText
        color: Theme.red
        font.pixelSize: Theme.fontSm
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 10
        Item { Layout.fillWidth: true }
        NeonButton {
            text: "Cancelar"
            variant: "ghost"
            onClicked: root.close()
        }
        NeonButton {
            text: root.draftMode ? "Confirmar contas" : "Salvar contas"
            glyph: Icons.glyph("check")
            onClicked: {
                var payload = root.buildPayload()
                if (!payload) return

                if (root.draftMode) {
                    if (root.draftCallback)
                        root.draftCallback(payload)
                    root.close()
                } else {
                    var err = App.saveAthleteAccounts(root.teamId, root.originalPlayerId, payload)
                    if (err === "")
                        root.close()
                    else
                        root.errorText = err
                }
            }
        }
    }
}
