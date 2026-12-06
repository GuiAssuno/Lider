// Gráfico de Vantagem de Ouro por Minuto (azul > 0 = Time Azul na frente; vermelho < 0 = Time Vermelho).
import QtQuick
import Lider

Canvas {
    id: root
    property var values: []

    onValuesChanged: requestPaint()
    onWidthChanged: requestPaint()
    onHeightChanged: requestPaint()

    onPaint: {
        var ctx = getContext("2d")
        ctx.reset()
        var v = values || []
        if (v.length < 2 || width < 80 || height < 60) return

        var maxAbs = 1000
        for (var i = 0; i < v.length; i++) {
            var a = Math.abs(Number(v[i]) || 0)
            if (a > maxAbs) maxAbs = a
        }
        maxAbs = Math.ceil(maxAbs / 1000) * 1000

        var padL = 48, padR = 14, padT = 12, padB = 24
        var w = width - padL - padR
        var h = height - padT - padB
        var zeroY = padT + h / 2

        function px(idx) { return padL + w * idx / (v.length - 1) }
        function py(val) { return zeroY - (Number(val) || 0) / maxAbs * (h / 2) }

        // Grade horizontal + rótulos de ouro
        ctx.font = "11px sans-serif"
        ctx.textAlign = "right"
        var steps = [maxAbs, maxAbs / 2, 0, -maxAbs / 2, -maxAbs]
        for (var s = 0; s < steps.length; s++) {
            var gy = py(steps[s])
            ctx.beginPath()
            ctx.moveTo(padL, gy)
            ctx.lineTo(padL + w, gy)
            ctx.lineWidth = steps[s] === 0 ? 1.5 : 1
            ctx.strokeStyle = steps[s] === 0 ? Theme.alpha(Theme.text, 0.35) : Theme.alpha(Theme.border, 0.5)
            ctx.stroke()
            ctx.fillStyle = Theme.textMuted
            var lbl = steps[s] === 0 ? "0" : ((steps[s] > 0 ? "+" : "") + (steps[s] / 1000).toFixed(1) + "k")
            ctx.fillText(lbl, padL - 6, gy + 4)
        }

        // Rótulos de minutos no eixo X (a cada 10 min)
        ctx.textAlign = "center"
        for (var m = 0; m < v.length; m += 10) {
            ctx.fillText(m + "m", px(m), height - 6)
        }

        // Área Azul (acima de zero)
        ctx.save()
        ctx.beginPath()
        ctx.rect(padL, padT, w, h / 2)
        ctx.clip()
        ctx.beginPath()
        ctx.moveTo(px(0), zeroY)
        for (var bi = 0; bi < v.length; bi++) ctx.lineTo(px(bi), py(v[bi]))
        ctx.lineTo(px(v.length - 1), zeroY)
        ctx.closePath()
        ctx.fillStyle = Theme.alpha(Theme.blue, 0.32)
        ctx.fill()
        ctx.beginPath()
        ctx.moveTo(px(0), py(v[0]))
        for (var bl = 1; bl < v.length; bl++) ctx.lineTo(px(bl), py(v[bl]))
        ctx.lineWidth = 2
        ctx.strokeStyle = Theme.blue
        ctx.stroke()
        ctx.restore()

        // Área Vermelha (abaixo de zero)
        ctx.save()
        ctx.beginPath()
        ctx.rect(padL, zeroY, w, h / 2)
        ctx.clip()
        ctx.beginPath()
        ctx.moveTo(px(0), zeroY)
        for (var ri = 0; ri < v.length; ri++) ctx.lineTo(px(ri), py(v[ri]))
        ctx.lineTo(px(v.length - 1), zeroY)
        ctx.closePath()
        ctx.fillStyle = Theme.alpha(Theme.red, 0.32)
        ctx.fill()
        ctx.beginPath()
        ctx.moveTo(px(0), py(v[0]))
        for (var rl = 1; rl < v.length; rl++) ctx.lineTo(px(rl), py(v[rl]))
        ctx.lineWidth = 2
        ctx.strokeStyle = Theme.red
        ctx.stroke()
        ctx.restore()
    }
}
