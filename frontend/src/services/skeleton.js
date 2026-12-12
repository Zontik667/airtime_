const BONES = [[11, 12], [11, 13], [13, 15], [12, 14], [14, 16], [11, 23], [12, 24], [23, 24],
  [23, 25], [25, 27], [24, 26], [26, 28], [27, 29], [29, 31], [27, 31], [28, 30], [30, 32], [28, 32]]
const FEET = [27, 28, 29, 30, 31, 32]

// lm: 33 entries of [x, y, visibility], x/y normalised to the frame
export function drawSkeleton(canvas, lm, width, height) {
  if (canvas.width !== width || canvas.height !== height) {
    canvas.width = width
    canvas.height = height
  }
  const ctx = canvas.getContext('2d')
  ctx.clearRect(0, 0, width, height)
  if (!lm) return
  const unit = Math.max(width, height) / 400
  const seen = (i) => lm[i][2] > 0.5
  ctx.lineCap = 'round'
  ctx.lineWidth = unit
  ctx.strokeStyle = 'rgba(255,255,255,0.75)'
  for (const [a, b] of BONES) {
    if (!seen(a) || !seen(b)) continue
    ctx.beginPath()
    ctx.moveTo(lm[a][0] * width, lm[a][1] * height)
    ctx.lineTo(lm[b][0] * width, lm[b][1] * height)
    ctx.stroke()
  }
  for (let i = 11; i < 33; i++) {
    if (!seen(i)) continue
    const foot = FEET.includes(i)
    ctx.fillStyle = foot ? '#29a8ff' : '#ffffff'
    ctx.beginPath()
    ctx.arc(lm[i][0] * width, lm[i][1] * height, unit * (foot ? 1.8 : 1.1), 0, 7)
    ctx.fill()
  }
}

// people: [{ id, label, boxes }], boxes[frame] = [x0, y0, x1, y1] normalised or null
export function drawPeople(canvas, people, frame, selectedId, width, height) {
  const ctx = canvas.getContext('2d')
  const unit = Math.max(width, height) / 400
  ctx.lineJoin = 'round'
  ctx.font = `700 ${unit * 5.5}px Inter Variable, system-ui, sans-serif`
  ctx.textBaseline = 'alphabetic'
  // the chosen person is drawn last so it stays on top
  const order = [...people].sort((a, b) => (a.id === selectedId) - (b.id === selectedId))
  for (const p of order) {
    const b = p.boxes[frame]
    if (!b) continue
    const on = p.id === selectedId
    const x = b[0] * width, y = b[1] * height, w = (b[2] - b[0]) * width, h = (b[3] - b[1]) * height
    const color = on ? '#29a8ff' : 'rgba(255,255,255,0.55)'
    ctx.lineWidth = unit * (on ? 1.8 : 1)
    ctx.strokeStyle = color
    ctx.setLineDash(on ? [] : [unit * 4, unit * 3])
    ctx.strokeRect(x, y, w, h)
    ctx.setLineDash([])
    const text = on ? `${p.label} · JUMPER` : `${p.label} · tap to select`
    const tw = ctx.measureText(text).width + unit * 6
    const th = unit * 9
    const ty = Math.max(y - th, 0)
    ctx.fillStyle = on ? '#29a8ff' : 'rgba(0,0,0,0.65)'
    ctx.fillRect(x, ty, tw, th)
    ctx.fillStyle = on ? '#08090b' : '#ffffff'
    ctx.fillText(text, x + unit * 3, ty + unit * 6.4)
  }
}
