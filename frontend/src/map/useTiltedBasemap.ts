// Góc 3D: làm dịu bản đồ nền (cả thành phố cùng tông xanh đậm, ẩn tên đường và đường sân bay
// đã vẽ riêng).
// Về góc phẳng thì trả lại đúng như cũ.
import { useEffect } from 'react'
import type { MapInstance } from 'react-map-gl/maplibre'
import { tokenRgb } from './colors'

export function useTiltedBasemap(map: MapInstance | null, tilted: boolean) {
  useEffect(() => {
    if (!map || !tilted) return
    const [canvas, surface] = [tokenRgb('canvas'), tokenRgb('surface')]
    const blend = (a: number[], b: number[], t: number) =>
      `rgb(${a.map((c, i) => Math.round(c + (b[i] - c) * t)).join(', ')})`
    // mảng tô (nước, cây, nhà) và đường cùng tông xanh, nếu không còn lại những mảng nâu xám
    type Paint = 'background-color' | 'fill-color' | 'fill-extrusion-color' | 'line-color'
    const paint: Record<string, [Paint, string]> = {
      background: ['background-color', blend(canvas, surface, 0.5)],
      fill: ['fill-color', blend(surface, surface, 0)],
      'fill-extrusion': ['fill-extrusion-color', blend(surface, surface, 0)],
      line: ['line-color', blend(surface, tokenRgb('line'), 0.35)],
    }
    const undo: [string, () => void][] = []
    for (const { id, type } of map.getStyle().layers) {
      if (type === 'symbol' || id.startsWith('aeroway')) {
        const before = map.getLayoutProperty(id, 'visibility') ?? 'visible'
        map.setLayoutProperty(id, 'visibility', 'none')
        undo.push([id, () => map.setLayoutProperty(id, 'visibility', before)])
      } else if (paint[type]) {
        const [property, color] = paint[type]
        const before = map.getPaintProperty(id, property)
        map.setPaintProperty(id, property, color)
        undo.push([id, () => map.setPaintProperty(id, property, before)])
      }
    }
    // style nền có thể đã đổi (mất mạng): lớp không còn thì bỏ qua
    return () => undo.forEach(([id, restore]) => map.getLayer(id) && restore())
  }, [map, tilted])
}
