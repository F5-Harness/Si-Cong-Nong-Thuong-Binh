import type { Point, TrackState } from '../data/select'

export type Offset = [number, number] // px, trục y hướng xuống

const HEIGHT_PX = 22
export const MARKER_PX = 22 // cạnh ô chiếm của dấu UAV
export const CLUSTER_PX = 42 // đường kính vòng gom
const BELOW: Offset = [0, 24]
const RANK = { danger: 0, warning: 1, watch: 2 }

// cỡ chữ 13 đậm, cộng lề hai bên; ước lượng dư một chút
const widthPx = (text: string) => text.length * 8.5 + 12

interface Box {
  x: number
  y: number
  w: number
  h: number
}
const hit = (a: Box, b: Box) =>
  Math.abs(a.x - b.x) * 2 < a.w + b.w && Math.abs(a.y - b.y) * 2 < a.h + b.h

// Chọn chỗ cho nhãn UAV quanh dấu của nó: dưới, trên, phải, trái. Mục đang chọn và nguy cơ cao
// được chọn trước. `obstacles` là các dấu và vòng gom mà nhãn nên né. Hết chỗ thì bỏ nhãn (dấu UAV vẫn còn),
// trừ mục đang chọn, mục mất dấu và mục Khẩn: ba loại này luôn có nhãn, dù phải chạm nhau.
export function placeLabels(
  states: TrackState[],
  text: (s: TrackState) => string,
  metersPerPx: number,
  selectedId: string | null,
  obstacles: { id?: string; position: Point; size_px: number }[] = [],
): Map<string, Offset> {
  const at = (s: { position: Point }) => ({ x: s.position[0] / metersPerPx, y: -s.position[1] / metersPerPx })
  const rank = (s: TrackState) => (s.id === selectedId ? -2 : s.lost ? -1 : RANK[s.current.level])
  const marks = obstacles.map((o) => ({ ...at(o), id: o.id, w: o.size_px, h: o.size_px }))
  const placed: Box[] = []
  const offsets = new Map<string, Offset>()

  for (const s of [...states].sort((a, b) => rank(a) - rank(b))) {
    const { x, y } = at(s)
    const w = widthPx(text(s))
    const side = w / 2 + 16
    const spots: Offset[] = [BELOW, [0, -24], [side, 0], [-side, 0]]
    const box = ([dx, dy]: Offset): Box => ({ x: x + dx, y: y + dy, w, h: HEIGHT_PX })
    const spot =
      spots.find((o) => {
        const b = box(o)
        return !placed.some((p) => hit(b, p)) && !marks.some((m) => m.id !== s.id && hit(b, m))
      }) ??
      spots.find((o) => !placed.some((p) => hit(box(o), p))) ??
      (rank(s) <= RANK.danger ? BELOW : undefined)
    if (!spot) continue
    offsets.set(s.id, spot)
    placed.push(box(spot))
  }
  return offsets
}
