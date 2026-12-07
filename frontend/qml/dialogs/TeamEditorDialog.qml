// Cadastro/edição de time: nome, abreviação, logo e membros com rota (RF-L07..L09, RNF-L02).
import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs
import QtQuick.Layouts
import Lider
import Lider.Core

NeonPopup {
    id: root
    dialogWidth: 710
    property string teamId: ""
    property string logoPath: ""
    property string errorText: ""
    readonly property var roles: ["Top", "Jungle", "Mid", "ADC", "Sup"]

    ListModel { id: members }

    function _parseAlts(jsonStr) {
        if (!jsonStr || jsonStr === "") return []
        try { return JSON.parse(jsonStr) || [] } catch (e) { return [] }
    }

    function openNew() {
        teamId = ""; title = "Novo time"; errorText = ""; logoPath = ""
        name.text = ""; tag.text = ""
        members.clear()
        members.append({ memberId: "", nick: "", tag: "", role: roles[0], iconUrl: "", altAccountsJson: "[]" })
        members.append({ memberId: "", nick: "", tag: "", role: roles[1], iconUrl: "", altAccountsJson: "[]" })
        open()
    }
    function openEdit(team) {
        teamId = team.id; title = "Editar time"; errorText = ""; logoPath = team.logoPath || ""
        name.text = team.name; tag.text = team.tag
        members.clear()
        for (var i = 0; i < team.members.length; i++) {
            var m = team.members[i]
            var r = (m.role && roles.indexOf(m.role) >= 0) ? m.role : roles[i % roles.length]
            members.append({
                memberId: m.id || "",
                nick: m.nick || "",
                tag: m.tag || "",
                role: r,
                iconUrl: m.iconUrl || "",
                altAccountsJson: JSON.stringify(m.altAccounts || [])
            })
        }
        open()
    }
    function collect() {
        var list = []
        for (var i = 0; i < members.count; i++) {
            var m = members.get(i)
            if (m.nick.trim() !== "") {
                list.push({
                    id: m.memberId || "",
                    nick: m.nick.trim(),
                    tag: m.tag.trim(),
                    role: m.role || roles[i % roles.length],
                    altAccounts: root._parseAlts(m.altAccountsJson)
                })
            }
        }
        return { id: teamId, name: name.text.trim(), tag: tag.text.trim().toUpperCase(), logoPath: logoPath, members: list }
    }

    FileDialog {
        id: fileDialog
        title: "Escolher logo do time"
        nameFilters: ["Imagens (*.png *.jpg *.jpeg *.webp)"]
        onAccepted: {
            var err = App.validateLogo(selectedFile)
            root.errorText = err
            if (err === "") root.logoPath = selectedFile.toString()
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 14
        Avatar { size: 64; text: tag.text || name.text; source: root.logoPath }
        ColumnLayout {
            spacing: 6
            NeonButton { text: "Escolher logo"; variant: "ghost"; onClicked: fileDialog.open() }
            Text { text: "PNG, JPG ou WebP · até 2 MB"; color: Theme.textMuted; font.pixelSize: Theme.fontXs }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 10
        NeonTextField { id: name; Layout.fillWidth: true; label: "Nome do time" }
        NeonTextField { id: tag; Layout.preferredWidth: 120; label: "Abreviação" }
    }

    RowLayout {
        Layout.fillWidth: true
        Text { text: "Jogadores (" + members.count + ")"; color: Theme.text; font.pixelSize: Theme.fontMd; font.bold: true }
        Item { Layout.fillWidth: true }
        NeonButton {
            text: "Adicionar"
            glyph: Icons.glyph("add")
            variant: "ghost"
            onClicked: members.append({
                memberId: "",
                nick: "",
                tag: "",
                role: root.roles[members.count % root.roles.length],
                iconUrl: "",
                altAccountsJson: "[]"
            })
        }
    }
    // Lista rolável: sem limite máximo de jogadores (RF-L09)
    ListView {
        id: list
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(contentHeight, 250)
        clip: true
        spacing: 8
        model: members
        delegate: RowLayout {
            id: mrow
            required property int index
            required property string memberId
            required property string nick
            required property string tag
            required property string role
            required property string iconUrl
            required property string altAccountsJson
            readonly property var parsedAlts: root._parseAlts(mrow.altAccountsJson)
            width: list.width
            spacing: 8
            Avatar { size: 32; text: mrow.nick || "?"; source: mrow.iconUrl || ""; ring: Theme.accent }
            NeonTextField {
                Layout.fillWidth: true
                placeholder: "Nick principal"
                text: mrow.nick
                onTextChanged: {
                    if (text !== mrow.nick) {
                        members.setProperty(mrow.index, "nick", text)
                        members.setProperty(mrow.index, "memberId", "")
                        members.setProperty(mrow.index, "iconUrl", "")
                    }
                }
            }
            NeonTextField {
                Layout.preferredWidth: 92
                placeholder: "Tag"
                text: mrow.tag
                onTextChanged: {
                    if (text !== mrow.tag) {
                        members.setProperty(mrow.index, "tag", text)
                        members.setProperty(mrow.index, "memberId", "")
                        members.setProperty(mrow.index, "iconUrl", "")
                    }
                }
            }
            NeonComboBox {
                Layout.preferredWidth: 104
                model: root.roles
                currentIndex: Math.max(0, root.roles.indexOf(mrow.role))
                onActivated: i => members.setProperty(mrow.index, "role", root.roles[i])
            }
            NeonButton {
                compact: true
                variant: "ghost"
                glyph: Icons.glyph("user")
                text: mrow.parsedAlts.length > 0 ? ("Contas (+" + mrow.parsedAlts.length + ")") : "Contas"
                onClicked: {
                    var idx = mrow.index
                    accountsDialog.openDraft({
                        id: mrow.memberId,
                        nick: mrow.nick,
                        tag: mrow.tag,
                        role: mrow.role,
                        iconUrl: mrow.iconUrl,
                        altAccounts: mrow.parsedAlts
                    }, function(res) {
                        members.setProperty(idx, "memberId", res.primary.id || "")
                        members.setProperty(idx, "nick", res.primary.nick || "")
                        members.setProperty(idx, "tag", res.primary.tag || "")
                        members.setProperty(idx, "iconUrl", res.primary.iconUrl || "")
                        members.setProperty(idx, "altAccountsJson", JSON.stringify(res.altAccounts || []))
                    })
                }
            }
            Rectangle {
                Layout.preferredWidth: 26
                Layout.preferredHeight: 26
                radius: 6
                color: "transparent"
                Text {
                    anchors.centerIn: parent
                    text: Icons.glyph("close")
                    color: members.count > 2 ? Theme.red : Theme.textMuted
                    font.pixelSize: 16
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        if (members.count > 2)
                            members.remove(mrow.index)
                        else
                            root.errorText = "Um time precisa de pelo menos 2 jogadores."
                    }
                }
            }
        }
    }

    AthleteAccountsDialog { id: accountsDialog }

    Text { visible: root.errorText !== ""; text: root.errorText; color: Theme.red; font.pixelSize: Theme.fontSm; Layout.fillWidth: true; wrapMode: Text.WordWrap }
    RowLayout {
        Layout.fillWidth: true
        Item { Layout.fillWidth: true }
        NeonButton { text: "Cancelar"; variant: "ghost"; onClicked: root.close() }
        NeonButton {
            text: "Salvar"
            onClicked: {
                var err = App.saveTeam(root.collect())
                if (err === "") root.close(); else root.errorText = err
            }
        }
    }
}
