// Cảnh sân bay 3D dựng từ dữ liệu OpenStreetMap (tsn-airport.json). Chỉ để minh họa.
import type { Layer } from '@deck.gl/core'
import {
  ColumnLayer,
  LineLayer,
  PathLayer,
  PolygonLayer,
  ScatterplotLayer,
  TextLayer,
} from '@deck.gl/layers'
import { ScenegraphLayer } from '@deck.gl/mesh-layers'
import type { Meta } from '../data/schema'
import { tokenRgb } from './colors'
import { M_PER_DEG_LAT, toLonLat } from './view'

export type LonLat = [number, number]
type Xyz = [number, number, number]

export interface Runway {
  ref: string
  width_m: number
  path: LonLat[]
}

export interface Building {
  kind: 'terminal' | 'hangar' | 'inside' | 'outside'
  name?: string
  height_m: number
  polygon: LonLat[]
}

export interface Airport {
  source: string
  runways: Runway[]
  taxiways: { path: LonLat[] }[]
  aprons: { polygon: LonLat[] }[]
  buildings: Building[]
  towers: { name: string; position: LonLat }[]
  anchor: LonLat // gốc của mô hình airport.glb
}

// Trục của đường băng trong mét: điểm cách đầu `from` một đoạn s, lệch ngang c
function runwayFrame(from: LonLat, to: LonLat) {
  const at = toLonLat({ lon_deg: from[0], lat_deg: from[1] })
  const dx = (to[0] - from[0]) * M_PER_DEG_LAT * Math.cos((from[1] * Math.PI) / 180)
  const dy = (to[1] - from[1]) * M_PER_DEG_LAT
  const length = Math.hypot(dx, dy)
  const [ux, uy] = [dx / length, dy / length]
  return {
    length,
    heading_deg: (Math.atan2(dx, dy) * 180) / Math.PI,
    at: (s: number, c = 0): LonLat => at(ux * s - uy * c, uy * s + ux * c),
  }
}

export function runwayDesignators({ ref, path }: Runway) {
  const ends = [
    [path[0], path[path.length - 1]],
    [path[path.length - 1], path[0]],
  ]
  return ends.map(([from, to]) => {
    const frame = runwayFrame(from, to)
    const text = ref.split('/').find((part) => {
      const diff = ((parseInt(part, 10) * 10 - frame.heading_deg + 540) % 360) - 180
      return Math.abs(diff) <= 20
    })
    if (!text) throw new Error(`Ký hiệu ${ref} không khớp hướng ${frame.heading_deg.toFixed(0)}°`)
    // chữ nằm trên mặt đường, quay theo hướng hạ cánh
    return { text, position: frame.at(90), angle: -frame.heading_deg }
  })
}

function runwayDetails({ width_m, path }: Runway) {
  const frame = runwayFrame(path[0], path[path.length - 1])
  const bar = (s0: number, s1: number, c: number, w: number): LonLat[] => [
    frame.at(s0, c - w / 2),
    frame.at(s1, c - w / 2),
    frame.at(s1, c + w / 2),
    frame.at(s0, c + w / 2),
  ]
  const markings: LonLat[][] = []
  const lights: LonLat[] = []
  // vạch đầu đường băng ở hai đầu
  for (const s of [6, frame.length - 36])
    for (const k of [-4, -3, -2, -1, 1, 2, 3, 4])
      markings.push(bar(s, s + 30, (k * width_m) / 10, 2))
  // vạch tim
  for (let s = 160; s < frame.length - 190; s += 60) markings.push(bar(s, s + 30, 0, 2))
  for (let s = 0; s <= frame.length; s += 60)
    lights.push(frame.at(s, width_m / 2 + 2), frame.at(s, -width_m / 2 - 2))
  return { markings, lights }
}

export interface CorridorShape {
  faces: Xyz[][] // mặt trần: tiếp cận, trên đường băng, cất cánh
  edges: Xyz[][] // hai mép trần; hình chiếu mặt đất là đa giác vùng
}

// Cùng hình học với geofence: |c| ≤ W, s ∈ [-E, L+E], trần = margin + d_end·tan(dốc)
export function corridorShape(zone: Meta['zones'][number]): CorridorShape | null {
  const { runway_endpoints_m, half_width_m, extension_m, slope_deg, safety_margin_m } = zone
  // schema bảo đảm năm khóa này có đủ hoặc không có khóa nào
  if (!runway_endpoints_m || half_width_m === undefined) return null
  if (extension_m === undefined || slope_deg === undefined || safety_margin_m === undefined)
    return null
  const [[x0, y0], [x1, y1]] = runway_endpoints_m
  const length = Math.hypot(x1 - x0, y1 - y0)
  const [ux, uy] = [(x1 - x0) / length, (y1 - y0) / length]
  const end = safety_margin_m + extension_m * Math.tan((slope_deg * Math.PI) / 180)
  const profile: [number, number][] = [
    [-extension_m, end],
    [0, safety_margin_m],
    [length, safety_margin_m],
    [length + extension_m, end],
  ]
  const at = (s: number, c: number, z: number): Xyz => [
    x0 + ux * s - uy * c,
    y0 + uy * s + ux * c,
    z,
  ]
  const w = half_width_m
  const faces = profile
    .slice(1)
    .map(([s1, z1], i) => {
      const [s0, z0] = profile[i]
      return [at(s0, -w, z0), at(s1, -w, z1), at(s1, w, z1), at(s0, w, z0)]
    })
  const edges = [-w, w].map((c) => profile.map(([s, z]) => at(s, c, z)))
  return { faces, edges }
}

// màu pha giữa hai token, để không chép mã màu
const blend = (a: string, b: string, t: number): Xyz => {
  const [from, to] = [tokenRgb(a), tokenRgb(b)]
  return [0, 1, 2].map((i) => Math.round(from[i] + (to[i] - from[i]) * t)) as Xyz
}

const flat = { depthCompare: 'always' as const } // lớp sát đất: vẽ theo thứ tự, không tranh độ sâu

// buildLayers chạy lại mỗi nhịp phát: dữ liệu dẫn xuất phải giữ nguyên tham chiếu, nếu không
// deck.gl dựng lại hình học của cả sân bay mỗi lần
const derived = new WeakMap<Airport, ReturnType<typeof derive>>()
function derive(airport: Airport) {
  const details = airport.runways.map(runwayDetails)
  return {
    markings: details.flatMap((d) => d.markings),
    lights: details.flatMap((d) => d.lights),
    designators: airport.runways.flatMap(runwayDesignators),
    blocks: airport.buildings.filter((d) => d.kind === 'inside' || d.kind === 'outside'),
    anchor: [airport.anchor],
    labels: [
      ...airport.buildings
        // nhãn ngắn "Nhà ga T1" cho đỡ chồng; nhà ga không có số thì không ghi
        .filter((b) => b.kind === 'terminal' && /T\d/.test(b.name ?? ''))
        .map((b) => ({
          text: `Nhà ga ${/T\d/.exec(b.name!)![0]}`,
          position: [...b.polygon[0], b.height_m + 35] as Xyz,
        })),
      ...airport.towers.map((t) => ({
        text: 'Đài kiểm soát',
        position: [...t.position, 110] as Xyz,
      })),
    ],
  }
}
function cached(airport: Airport) {
  let value = derived.get(airport)
  if (!value) derived.set(airport, (value = derive(airport)))
  return value
}

// Lớp phẳng của sân bay, vẽ trước vòng tầm và vùng cấm
export function airportGround(airport: Airport): Layer[] {
  const data = cached(airport)
  return [
    new PolygonLayer<Airport['aprons'][number]>({
      id: 'airport-aprons',
      data: airport.aprons,
      getPolygon: (d) => d.polygon,
      getFillColor: blend('surface', 'line', 0.35),
      stroked: false,
      parameters: flat,
    }),
    new PathLayer<Airport['taxiways'][number]>({
      id: 'airport-taxiways',
      data: airport.taxiways,
      getPath: (d) => d.path,
      getColor: tokenRgb('line'),
      getWidth: 18,
      widthMinPixels: 1,
      jointRounded: true,
      parameters: flat,
    }),
    new PathLayer<Runway>({
      id: 'airport-runways',
      data: airport.runways,
      getPath: (d) => d.path,
      getColor: tokenRgb('canvas'),
      getWidth: (d) => d.width_m,
      widthMinPixels: 4,
      parameters: flat,
    }),
    new PolygonLayer<LonLat[]>({
      id: 'airport-markings',
      data: data.markings,
      getPolygon: (d) => d,
      getFillColor: [...tokenRgb('ink'), 210],
      stroked: false,
      parameters: flat,
    }),
    new ScatterplotLayer<LonLat>({
      id: 'airport-lights',
      data: data.lights,
      getPosition: (d) => d,
      getRadius: 2.2,
      radiusMinPixels: 1,
      getFillColor: tokenRgb('ink'),
      parameters: flat,
    }),
    new TextLayer<ReturnType<typeof runwayDesignators>[number]>({
      id: 'airport-designators',
      data: data.designators,
      getPosition: (d) => d.position,
      getText: (d) => d.text,
      getAngle: (d) => d.angle,
      billboard: false,
      getSize: 26,
      sizeUnits: 'meters',
      sizeMinPixels: 10,
      getColor: tokenRgb('ink'),
      fontWeight: 700,
      parameters: flat,
    }),
  ]
}

// Khối nổi: nhà ga, hangar, đài và máy bay đỗ nằm trong airport.glb (scripts/build_airport.py);
// nhà xung quanh chỉ dựng khối thấp, mờ
export function airportSolids(airport: Airport): Layer[] {
  const fill: Record<'inside' | 'outside', [number, number, number, number]> = {
    inside: [...tokenRgb('line'), 240],
    outside: [...tokenRgb('surface'), 200],
  }
  const data = cached(airport)
  return [
    new PolygonLayer<Building>({
      id: 'airport-buildings',
      data: data.blocks,
      extruded: true,
      getPolygon: (d) => d.polygon,
      getElevation: (d) => d.height_m,
      getFillColor: (d) => fill[d.kind as 'inside' | 'outside'],
      // khối dựng sáng hơn mô hình dưới cùng một nguồn sáng, nên hạ độ phản xạ
      material: { ambient: 0.35, diffuse: 0.22, shininess: 4, specularColor: [10, 14, 20] },
    }),
    // bóng đổ: vẽ lại chính mô hình, ép bẹp xuống đất theo một hướng nắng
    new ScenegraphLayer<LonLat>({
      id: 'airport-shadow',
      data: data.anchor,
      getPosition: (d) => d,
      scenegraph: `${import.meta.env.BASE_URL}airport/airport.glb`,
      getTransformMatrix: [1, 0, 0, 0, 0.9, 0.65, 0, 0, 0, -1, 0, 0, 0, 0, 0.2, 1],
      getColor: tokenRgb('canvas'),
      _lighting: 'flat',
      parameters: { depthCompare: 'always', depthWriteEnabled: false },
    }),
    new ScenegraphLayer<LonLat>({
      id: 'airport-model',
      data: data.anchor,
      getPosition: (d) => d,
      scenegraph: `${import.meta.env.BASE_URL}airport/airport.glb`,
      getOrientation: [0, 0, 90], // glTF trục Y là trục đứng
      _lighting: 'pbr',
    }),
    new ScenegraphLayer<LonLat>({
      id: 'airport-ribs',
      data: data.anchor,
      getPosition: (d) => d,
      scenegraph: `${import.meta.env.BASE_URL}airport/airport-ribs.glb`,
      getOrientation: [0, 0, 90],
      _lighting: 'pbr',
    }),
    new TextLayer<{ text: string; position: Xyz }>({
      id: 'airport-labels',
      data: data.labels,
      getPosition: (d) => d.position,
      getText: (d) => d.text,
      getColor: tokenRgb('ink'),
      getSize: 12,
      characterSet: 'auto',
      fontFamily: 'Be Vietnam Pro, sans-serif',
      background: true,
      getBackgroundColor: [...tokenRgb('surface'), 200],
      backgroundPadding: [5, 2],
      parameters: flat,
    }),
  ]
}

type MeterProps = {
  coordinateSystem: 'meter-offsets'
  coordinateOrigin: Xyz
}

// Trạm thu, thiết bị phát và hành lang lấy từ meta.json của lần chạy
export function runSolids(
  meta: Meta,
  meters: MeterProps,
  showCorridor: boolean,
  target: Xyz | null,
): Layer[] {
  const [gx, gy, gz] = meta.gnb_m
  const ues = (meta.ues_m ?? []).map((p, i) => ({ text: `Thiết bị phát ${i + 1}`, position: p }))
  // đường tín hiệu minh họa: thiết bị phát → mục tiêu → trạm; không phải số đo
  const links: Xyz[][] = target ? [...ues.map((u) => [u.position, target]), [target, meta.gnb_m]] : []
  const corridors = showCorridor ? meta.zones.map(corridorShape).filter((c) => c !== null) : []
  return [
    new ColumnLayer<Xyz>({
      ...meters,
      id: 'gnb-mast',
      data: [[gx, gy, 0]],
      getPosition: (d) => d,
      getElevation: gz,
      radius: 3,
      extruded: true,
      getFillColor: tokenRgb('accent'),
    }),
    new ScatterplotLayer<Xyz>({
      ...meters,
      id: 'gnb-head',
      data: [[gx, gy, gz]],
      getPosition: (d) => d,
      getRadius: 6,
      radiusUnits: 'pixels',
      billboard: true,
      getFillColor: tokenRgb('accent'),
      parameters: flat,
    }),
    new ScatterplotLayer<{ position: Xyz }>({
      ...meters,
      id: 'ues',
      data: ues,
      getPosition: (d) => d.position,
      getRadius: 5,
      radiusUnits: 'pixels',
      billboard: true,
      getFillColor: tokenRgb('ink'),
      parameters: flat,
    }),
    new TextLayer<{ text: string; position: Xyz }>({
      ...meters,
      id: 'ue-labels',
      data: ues,
      getPosition: (d) => d.position,
      getText: (d) => d.text,
      getColor: tokenRgb('muted'),
      getSize: 12,
      getPixelOffset: [0, 16],
      characterSet: 'auto',
      fontFamily: 'Be Vietnam Pro, sans-serif',
      parameters: flat,
    }),
    new TextLayer<{ text: string; position: Xyz }>({
      ...meters,
      id: 'gnb-label',
      data: [{ text: 'Trạm 5G', position: meta.gnb_m }],
      getPosition: (d) => d.position,
      getText: (d) => d.text,
      getColor: tokenRgb('accent'),
      getSize: 15,
      fontWeight: 700,
      // bên phải chân cột: phía trên bị nhãn UAV đè, bên trái bị đường tín hiệu cắt ngang
      getTextAnchor: 'start',
      getPixelOffset: [14, 20],
      characterSet: 'auto',
      fontFamily: 'Be Vietnam Pro, sans-serif',
      background: true,
      getBackgroundColor: [...tokenRgb('surface'), 220],
      backgroundPadding: [6, 3],
      parameters: flat,
    }),
    new LineLayer<Xyz[]>({
      ...meters,
      id: 'signal-path',
      data: links,
      getSourcePosition: (d) => d[0],
      getTargetPosition: (d) => d[1],
      getColor: [...tokenRgb('accent'), 150],
      getWidth: 2,
      widthUnits: 'pixels',
      parameters: flat,
    }),
    new PolygonLayer<Xyz[]>({
      ...meters,
      id: 'corridor-ceiling',
      data: corridors.flatMap((c) => c.faces),
      getPolygon: (d) => d,
      getFillColor: [...tokenRgb('danger'), 22],
      stroked: false,
      parameters: { depthWriteEnabled: false },
    }),
    new PathLayer<Xyz[]>({
      ...meters,
      id: 'corridor-edges',
      data: corridors.flatMap((c) => c.edges),
      getPath: (d) => d,
      getColor: [...tokenRgb('danger'), 80],
      getWidth: 1.5,
      widthUnits: 'pixels',
      billboard: true,
    }),
  ]
}
