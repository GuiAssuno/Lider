// SelectBox estilizado no tema neon escuro (mesma altura/borda de NeonTextField).
import QtQuick
import QtQuick.Controls
import Lider

ComboBox {
    id: root
    implicitHeight: 42
    implicitWidth: 112
    font.pixelSize: Theme.fontMd

    delegate: ItemDelegate {
        required property var modelData
        required property int index
        width: root.width
        height: 36
        highlighted: root.highlightedIndex === index
        contentItem: Text {
            text: modelData
            color: highlighted || root.currentIndex === index ? Theme.text : Theme.textDim
            font.pixelSize: Theme.fontMd
            font.bold: root.currentIndex === index
            verticalAlignment: Text.AlignVCenter
            leftPadding: 10
        }
        background: Rectangle {
            radius: 6
            color: highlighted ? Theme.alpha(Theme.accent, 0.25)
                   : (root.currentIndex === index ? Theme.alpha(Theme.accent, 0.14) : "transparent")
        }
    }

    indicator: Text {
        x: root.width - width - 10
        y: (root.height - height) / 2
        text: Icons.glyph("down")
        color: root.activeFocus || root.popup.visible ? Theme.accent : Theme.textMuted
        font.pixelSize: 10
    }

    contentItem: Text {
        leftPadding: 12
        rightPadding: 26
        text: root.displayText
        font: root.font
        color: Theme.text
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    background: Rectangle {
        radius: 10
        color: Theme.alpha(Theme.bg, 0.75)
        border.width: 1
        border.color: root.popup.visible || root.activeFocus ? Theme.accent : Theme.border
    }

    popup: Popup {
        y: root.height + 4
        width: root.width
        implicitHeight: contentItem.implicitHeight + 8
        padding: 4
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: root.popup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
        }
        background: Rectangle {
            radius: 10
            color: Theme.surfaceHi
            border.width: 1
            border.color: Theme.borderHi
        }
    }
}
