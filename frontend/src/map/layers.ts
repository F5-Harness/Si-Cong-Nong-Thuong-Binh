import type { Color, Layer } from '@deck.gl/core'
import { LineLayer, PathLayer, PolygonLayer, ScatterplotLayer, TextLayer } from '@deck.gl/layers'
import { LEVEL_INFO } from '../components/levels'
import { meters as formatMeters } from '../features/format'
import { airportGround, airportSolids, gnbTower, runSolids, type Airport } from './airport'
import { CLUSTER_RADIUS_PX, RING_RADII_M } from '../config'
import type { Meta, Run } from '../data/schema'
import { formatClock, type Point, type TrackState } from '../data/select'
import { clusterWatch, metersPerPixel, ringsVisible, type Cluster } from './cluster'
import { tokenRgb } from './colors'
import type { Theme } from '../theme'
import { GlowLayer } from './GlowLayer'
import { CLUSTER_PX, MARKER_PX, placeLabels, type Offset } from './labels'

// deck.gl chỉ nhớ 3 ảnh phông; ở đây nhiều kiểu chữ hơn nên ảnh bị dựng lại ở mỗi lần vẽ
TextLayer.fontAtlasCacheLimit = 8
const ZONE_LABEL = 'Vùng cấm (tạm)'

export function buildLayers(
  run: Run,
  states: TrackState[],
  selectedId: string | null,
  onSelect: (id: string) => void,
  zoom: number | null,
  onExpand: (cluster: Cluster) => void,
  tilted: boolean,
  airport: Airport | null = null,
  showCorridor = false,
  warmUp = false,
  theme: Theme = 'dark',
): Layer[] {
  const { lon_deg, lat_deg } = run.meta.origin
  // Toạ độ mục tiêu là mét ENU quanh origin, không cần đổi sang kinh vĩ độ
  const meters = {
    coordinateSystem: 'meter-offsets' as const,
    coordinateOrigin: [lon_deg, lat_deg, 0] as [number, number, number],
  }
  const { singles, clusters } =
    zoom === null
      ? { singles: states, clusters: [] }
      : clusterWatch(states, CLUSTER_RADIUS_PX * metersPerPixel(zoom, lat_deg), selectedId)
  const selected = states.filter((s) => s.id === selectedId)
  const labelled = singles.filter(
    // góc phẳng thêm nhãn mức Cảnh báo: dấu không tên đứng dưới nhãn mất dấu bị tưởng là mục đó bay tiếp.
    // Góc 3D không thêm, để nhãn khỏi chen vào nhãn Khẩn
    (s) => s.id === selectedId || s.current.level === 'danger' || (!tilted && s.current.level === 'warning') || s.lost,
  )

  // góc 3D: nhãn ghi thêm độ cao; một dòng để không che cảnh
  const labelText = (s: TrackState) => {
    if (s.lost) return `${s.id} · mất dấu từ ${formatClock(s.seen_s)}`
    return tilted ? `${s.id} · cao ${formatMeters(s.position[2])}` : s.id
  }
  // khi nghiêng, khoảng cách trên màn hình không còn tính được từ mét nên để nhãn ở chỗ mặc định
  const offsets =
    zoom === null || tilted
      ? null
      : placeLabels(labelled, labelText, metersPerPixel(zoom, lat_deg), selectedId, [
          ...singles.map((s) => ({ id: s.id, position: s.position, size_px: MARKER_PX })),
          ...clusters.map((c) => ({ position: c.position, size_px: CLUSTER_PX })),
        ])

  // tô theo mức mà vùng gây ra (docs/ux/design-tokens.md): cấm bay → Cảnh báo, hành lang → Khẩn
  const zoneColor = (z: Meta['zones'][number]) =>
    tokenRgb(z.kind === 'no_fly' ? 'warning' : 'danger')
  const onTop = { depthCompare: 'always' as const } // dấu và nhãn UAV không bị khối 3D che

  const zones = new PolygonLayer<Meta['zones'][number]>({
    ...meters,
    id: 'zones',
    data: run.meta.zones,
    getPolygon: (z) => z.polygon_m,
    // hành lang chiếm diện tích lớn: mặc định chỉ viền mờ để không át UAV
    // khi nghiêng thì vùng cấm chỉ giữ viền: mảng đỏ làm mặt đất ngả nâu
    getFillColor: (z) => {
      if (z.kind !== 'corridor') return [...zoneColor(z), tilted ? 0 : 36]
      return [...zoneColor(z), showCorridor ? (tilted ? 8 : 20) : 0]
    },
    getLineColor: (z) => {
      if (z.kind !== 'corridor') return [...zoneColor(z), tilted ? 120 : 255]
      return [...zoneColor(z), showCorridor ? (tilted ? 45 : 255) : 60]
    },
    getLineWidth: (z) => (z.kind === 'corridor' && !showCorridor ? 1 : 2),
    lineWidthUnits: 'pixels',
    parameters: onTop,
    updateTriggers: {
      getFillColor: [tilted, showCorridor],
      getLineColor: [tilted, showCorridor],
      getLineWidth: showCorridor,
    },
  })

  const trails = new PathLayer<TrackState>({
    ...meters,
    id: 'trails',
    data: singles.filter((s) => s.trail.length > 1),
    getPath: (s) => s.trail,
    // vệt đang chọn mờ dần về đoạn cũ (màu theo từng đỉnh, đỉnh cuối là vị trí mới nhất)
    getColor: (s): Color | Color[] => {
      const rgb = tokenRgb(s.current.level)
      if (s.id !== selectedId) return [...rgb, 90]
      return s.trail.map((_, i): Color => [...rgb, Math.round(40 + (215 * i) / (s.trail.length - 1))])
    },
    // góc 3D: vệt quay mặt về camera để không vỡ thành mảnh khi lại gần
    getWidth: (s) => (s.id === selectedId ? 2 : 1.5),
    billboard: tilted,
    widthUnits: 'pixels',
    // vị trí có nhiễu: khớp nối bo tròn để không thành gai nhọn, không làm mượt số liệu
    jointRounded: true,
    capRounded: true,
    updateTriggers: { getColor: selectedId, getWidth: selectedId },
  })

  // chỉ hiện khi nghiêng: bóng trên mặt đất và đường gióng lên UAV, độ cao đúng tỉ lệ
  const ground = ({ position: [x, y] }: TrackState): Point => [x, y, 0]
  const altitudeColor = (s: TrackState): [number, number, number, number] => [
    ...tokenRgb(s.current.level),
    s.lost ? 90 : 200,
  ]
  const shadows = new ScatterplotLayer<TrackState>({
    ...meters,
    id: 'shadows',
    visible: tilted,
    data: singles,
    getPosition: ground,
    getRadius: 4,
    radiusUnits: 'pixels',
    getFillColor: altitudeColor,
  })
  // LineLayer vẽ theo màn hình nên đoạn thẳng đứng vẫn có bề rộng; PathLayer thì không
  const dropLines = new LineLayer<TrackState>({
    ...meters,
    id: 'drop-lines',
    parameters: onTop,
    visible: tilted,
    data: singles,
    getSourcePosition: ground,
    getTargetPosition: (s) => s.position,
    getColor: altitudeColor,
    getWidth: 2,
    widthUnits: 'pixels',
  })

  const halo = new ScatterplotLayer<TrackState>({
    ...meters,
    id: 'selected',
    parameters: onTop,
    data: selected,
    getPosition: (s) => s.position,
    getRadius: tilted ? 24 : 20,
    radiusUnits: 'pixels',
    billboard: tilted,
    filled: false,
    stroked: true,
    getLineColor: tokenRgb(theme === 'light' ? 'ink' : 'accent'),
    getLineWidth: 2,
    lineWidthUnits: 'pixels',
  })

  // Ký hiệu theo mức (● ◆ ▲) để không chỉ dựa vào màu
  const markers = new TextLayer<TrackState>({
    ...meters,
    id: 'uavs',
    parameters: onTop,
    data: singles.filter((s) => !s.lost),
    getPosition: (s) => s.position,
    getText: (s) => LEVEL_INFO[s.current.level].symbol,
    getColor: (s) => [...tokenRgb(s.current.level), 255],
    // góc 3D: dấu to và có viền để không chìm vào sân bay; nền sáng luôn viền tối vì ◆ vàng nhạt trên nền trắng
    getSize: (s) => (s.id === selectedId ? (tilted ? 40 : 30) : tilted ? 30 : 22),
    fontSettings: tilted || theme === 'light' ? { sdf: true, fontSize: 96, buffer: 12, radius: 16 } : {},
    outlineWidth: tilted ? 6 : theme === 'light' ? 4 : 0,
    outlineColor: [...tokenRgb(theme === 'light' ? 'ink' : 'canvas'), 255],
    characterSet: Object.values(LEVEL_INFO).map((v) => v.symbol),
    pickable: true,
    onClick: ({ object }) => object && onSelect(object.id),
    updateTriggers: { getSize: [selectedId, tilted] },
  })

  // bóng mất dấu: giữ hình của mức nhưng rỗng và xám, không còn là cảnh báo đang sống
  const ghosts = new TextLayer<TrackState>({
    ...meters,
    id: 'uavs-lost',
    parameters: onTop,
    data: singles.filter((s) => s.lost),
    getPosition: (s) => s.position,
    getText: (s) => LEVEL_INFO[s.current.level].hollow,
    getColor: tokenRgb('muted'),
    fontWeight: 700,
    getSize: (s) => (s.id === selectedId ? (tilted ? 40 : 30) : tilted ? 30 : 22),
    characterSet: Object.values(LEVEL_INFO).map((v) => v.hollow),
    pickable: true,
    onClick: ({ object }) => object && onSelect(object.id),
    updateTriggers: { getSize: [selectedId, tilted] },
  })

  // nhãn mất dấu hay đè lên nhãn khác trong 3D: chỉ giữ khi đang chọn.
  // Góc phẳng: chỉ vẽ nhãn đã có chỗ đứng (placeLabels bỏ nhãn không còn chỗ, giữ nhãn đang chọn và mất dấu)
  const labelData = tilted
    ? labelled.filter((s) => !s.lost || s.id === selectedId)
    : offsets
      ? labelled.filter((s) => offsets.has(s.id))
      : labelled
  const labels = new TextLayer<TrackState>({
    ...meters,
    id: 'labels',
    parameters: onTop,
    data: labelData,
    getPosition: (s) => s.position,
    getText: labelText,
    getColor: tokenRgb('ink'),
    getSize: tilted ? 15 : 13,
    getPixelOffset: (s): Offset => offsets?.get(s.id) ?? (tilted ? [0, 22] : [0, 24]),
    getAlignmentBaseline: tilted ? 'top' : 'center',
    updateTriggers: { getText: tilted, getPixelOffset: [zoom, tilted, selectedId] },
    fontFamily: 'Be Vietnam Pro, sans-serif',
    fontWeight: 700,
    // 'auto' mà không có nhãn nào thì ảnh phông cao 0 px, WebGL báo "texSubImage2D: no canvas"
    characterSet: labelData.length > 0 ? 'auto' : ' ',
    background: true,
    getBackgroundColor: [...tokenRgb('surface'), 220],
    backgroundPadding: [6, 3],
  })

  // vòng tầm quanh gNB
  const [gx, gy] = run.meta.gnb_m
  const showRings = zoom !== null && ringsVisible(zoom, lat_deg)
  const rings = new ScatterplotLayer<number>({
    ...meters,
    id: 'rings',
    visible: showRings,
    data: RING_RADII_M,
    getPosition: () => [gx, gy, 0],
    getRadius: (r) => r,
    filled: false,
    stroked: true,
    getLineColor: theme === 'light' ? [...tokenRgb('muted'), 90] : [...tokenRgb('accent'), 45],
    getLineWidth: 1,
    lineWidthUnits: 'pixels',
    parameters: onTop,
  })
  const ringLabels = new TextLayer<{ text: string; y: number }>({
    ...meters,
    id: 'ring-labels',
    visible: showRings && !tilted, // nhãn tầm làm rối cảnh 3D
    data: [{ text: 'Trạm 5G', y: gy }, ...RING_RADII_M.map((r) => ({ text: `${r} m`, y: gy + r }))],
    getPosition: (d) => [gx, d.y, 0],
    getText: (d) => d.text,
    // nền sáng: chữ mờ thì dưới 4,5:1
    getColor: [...tokenRgb('muted'), theme === 'light' ? 255 : 190],
    getSize: 11,
    fontFamily: 'JetBrains Mono, monospace',
    // "Trạm" có chữ tiếng Việt, bộ ký tự mặc định chỉ có ASCII
    characterSet: 'auto',
  })

  // tên vùng đặt sát mép trên, bên trong ô; chỉ vùng một lớp (vùng tạm của mock) và chỉ ở góc phẳng
  const zoneLabels = new TextLayer<Meta['zones'][number]>({
    ...meters,
    id: 'zone-labels',
    parameters: onTop,
    visible: !tilted,
    data: run.meta.zones.filter((z) => !z.kind),
    getPosition: ({ polygon_m }) => {
      const xs = polygon_m.map(([x]) => x)
      return [(Math.min(...xs) + Math.max(...xs)) / 2, Math.max(...polygon_m.map(([, y]) => y))]
    },
    getText: () => ZONE_LABEL,
    getColor: tokenRgb('danger-ink'),
    getSize: 12,
    getPixelOffset: [0, 12],
    fontFamily: 'Be Vietnam Pro, sans-serif',
    fontWeight: 700,
    characterSet: ZONE_LABEL,
  })

  const clusterDots = new ScatterplotLayer<Cluster>({
    ...meters,
    id: 'clusters',
    parameters: onTop,
    data: clusters,
    getPosition: (c) => c.position,
    getRadius: 20,
    radiusUnits: 'pixels',
    getFillColor: tokenRgb('watch-soft'),
    stroked: true,
    getLineColor: tokenRgb('watch'),
    getLineWidth: 2,
    lineWidthUnits: 'pixels',
    pickable: true,
    onClick: ({ object }) => object && onExpand(object),
  })
  const clusterCounts = new TextLayer<Cluster>({
    ...meters,
    id: 'cluster-counts',
    parameters: onTop,
    data: clusters,
    getPosition: (c) => c.position,
    getText: (c) => `+${c.ids.length}`,
    getColor: tokenRgb('ink'),
    getSize: 13,
    fontWeight: 700,
    characterSet: '+0123456789', // không dùng 'auto': thường không có cụm nào (xem lớp labels)
  })

  // vẽ vô hình một lượt lúc mới tải để trình duyệt dựng sẵn shader, lần bấm 3D đầu đỡ đứng hình
  const scene = { visible: tilted || warmUp, opacity: tilted ? 1 : 0 }
  // dấu UAV vẽ sau nhãn để nhãn của mục tiêu khác không che mất mức cảnh báo
  // sân bay 3D chỉ hiện khi nghiêng; góc nhìn phẳng giữ nguyên
  const layers = [
    ...(airport ? airportGround(airport, theme === 'light').map((l) => l.clone(scene)) : []),
    rings,
    ringLabels,
    zones,
    ...(airport ? airportSolids(airport, theme === 'light').map((l) => l.clone(scene)) : []),
    ...gnbTower(run.meta, meters, zoom, theme === 'light').map((l) => l.clone(scene)),
    ...(tilted
      ? runSolids(
          run.meta,
          meters,
          showCorridor,
          selected.find((s) => !s.lost)?.position ?? null,
          zoom,
        )
      : []),
    shadows,
    dropLines,
    trails,
    halo,
    clusterDots,
    clusterCounts,
    zoneLabels,
    labels,
    ghosts,
    markers,
  ]
  // đổi giao diện thì mọi màu đã nạp lên GPU phải tính lại
  // quầng sáng cộng màu chỉ thấy trên nền tối
  return layers
    .filter((l) => theme === 'dark' || !(l instanceof GlowLayer))
    .map((l) => l.clone({ updateTriggers: { ...l.props.updateTriggers, all: theme } }))
}
