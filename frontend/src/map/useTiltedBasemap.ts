// Góc 3D: làm dịu bản đồ nền (cả thành phố cùng tông xanh đậm, ẩn tên đường và đường sân bay
// đã vẽ riêng).
// Về góc phẳng thì trả lại đúng như cũ.
import { useEffect } from 'react'
import type { MapInstance } from 'react-map-gl/maplibre'
import { tokenRgb } from './colors'

export function useTiltedBasemap(map: MapInstance | null, tilted: boolean) {
  useEffect(() => {
    if (!map || !tilted) return
    let undo: [string, () => void][] = []
    const apply = () => {
      const color = (name: string) => `rgb(${tokenRgb(`scene-${name}`).join(', ')})`
      type Paint = 'background-color' | 'fill-color' | 'fill-extrusion-color' | 'line-color'
      const paint: Record<string, [Paint, string]> = {
        background: ['background-color', color('ground')],
        fill: ['fill-color', color('land')],
        'fill-extrusion': ['fill-extrusion-color', color('land')],
        line: ['line-color', color('road')],
      }
      undo = []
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
    }
    apply()
    // đổi style (đổi giao diện) làm mất các ghi đè: tô lại trên style mới, bỏ các bước trả lại của style cũ
    map.on('style.load', apply)
    // lớp không còn thì bỏ qua
    return () => {
      map.off('style.load', apply)
      undo.forEach(([id, restore]) => map.getLayer(id) && restore())
    }
  }, [map, tilted])
}
