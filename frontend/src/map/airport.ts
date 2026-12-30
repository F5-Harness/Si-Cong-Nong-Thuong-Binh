// Cảnh sân bay 3D dựng từ dữ liệu OpenStreetMap (tsn-airport.json). Chỉ để minh họa.
import type { Layer } from '@deck.gl/core'
import {
  LineLayer,
  PathLayer,
  PolygonLayer,
  ScatterplotLayer,
  TextLayer,
} from '@deck.gl/layers'
import { ScenegraphLayer } from '@deck.gl/mesh-layers'
import { PaintedScenegraphLayer } from './PaintedScenegraphLayer'
import type { Meta } from '../data/schema'
import props from './airport-props.json'
import { tokenRgb } from './colors'
import { GlowLayer } from './GlowLayer'
import { GNB_SCALE } from '../config'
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

export interface RunwayLight {
  kind: 'edge' | 'threshold' | 'approach'
  position: LonLat
}

export function runwayDetails({ width_m, path }: Runway) {
  const frame = runwayFrame(path[0], path[path.length - 1])
  const bar = (s0: number, s1: number, c: number, w: number): LonLat[] => [
    frame.at(s0, c - w / 2),
    frame.at(s1, c - w / 2),
    frame.at(s1, c + w / 2),
    frame.at(s0, c + w / 2),
  ]
  const markings: LonLat[][] = []
  const lights: RunwayLight[] = []
  const light = (kind: RunwayLight['kind'], s: number, c: number) =>
    lights.push({ kind, position: frame.at(s, c) })
  // vạch đầu đường băng ở hai đầu
  for (const s of [6, frame.length - 36])
    for (const k of [-4, -3, -2, -1, 1, 2, 3, 4])
      markings.push(bar(s, s + 30, (k * width_m) / 10, 2))
  // vạch tim
  for (let s = 160; s < frame.length - 190; s += 60) markings.push(bar(s, s + 30, 0, 2))
  for (let s = 0; s <= frame.length; s += 60)
    for (const side of [-1, 1]) light('edge', s, side * (width_m / 2 + 2))
  // hàng đèn xanh ngang thềm và dãy đèn tiếp cận có thanh ngang, ở cả hai đầu
  for (const [end, out] of [
    [0, -1],
    [frame.length, 1],
  ]) {
    for (let c = -width_m / 2; c <= width_m / 2; c += width_m / 10) light('threshold', end + out * 4, c)
    for (let s = 30; s <= 420; s += 30) {
      const bar = s === 300 ? [-12, -8, -4, 0, 4, 8, 12] : [-2.5, 0, 2.5]
      for (const c of bar) light('approach', end + out * s, c)
    }
  }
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

type Matrix = number[] // 4×4 theo cột

// glTF: x tới trước, y đứng, z sang phải → mét đông/bắc/cao, mũi quay theo heading (0° = đông)
export function modelMatrix(heading_deg: number, scale = 1): Matrix {
  const [c, s] = [Math.cos, Math.sin].map((f) => f((heading_deg * Math.PI) / 180) * scale)
  return [c, s, 0, 0, 0, 0, scale, 0, s, -c, 0, 0, 0, 0, 0, 1]
}

// Bóng đổ: chính mô hình đó, ép bẹp xuống đất theo một hướng nắng
export function shadowMatrix(heading_deg: number, scale = 1): Matrix {
  const m = modelMatrix(heading_deg, scale)
  return [m[0], m[1], 0, 0, 0.9 * scale, 0.65 * scale, 0, 0, m[8], m[9], 0, 0, 0, 0, 0.2, 1]
}

const glb = (name: string) => `${import.meta.env.BASE_URL}airport/${name}.glb`

interface Stand {
  x: number // tâm máy bay, mét đông/bắc quanh anchor
  y: number
  heading_deg: number // hướng mũi, 0° = đông, ngược chiều kim đồng hồ
  scale: number
}

export const stands: Stand[] = props.stands
// cột đèn sân đỗ trong aircraft.glb, tính từ tâm máy bay
const standLamp = ({ x, y, heading_deg, scale }: Stand): Point2 => {
  const m = modelMatrix(heading_deg, scale)
  return [x + m[0] * 22 + m[8] * 16, y + m[1] * 22 + m[9] * 16]
}

type Point2 = [number, number]

interface Glow {
  position: Point2
  radius_m: number
  color: [number, number, number, number]
}
const glow = (position: Point2, radius_m: number, rgb: Xyz, alpha: number): Glow => ({
  position,
  radius_m,
  color: [...rgb, alpha],
})

// ngược với toLonLat: kinh vĩ độ → mét đông/bắc quanh anchor
const fromAnchor = ([lon0, lat0]: LonLat, [lon, lat]: LonLat): Point2 => [
  (lon - lon0) * M_PER_DEG_LAT * Math.cos((lat0 * Math.PI) / 180),
  (lat - lat0) * M_PER_DEG_LAT,
]

// Màu của vật thật (nhựa đường, sơn, đèn, bóng đổ): không đổi theo nền giao diện. Màu của mô hình .glb nằm ở palette() trong
// scripts/build_airport.py
const SCENE = {
  asphalt: [5, 11, 22] as Xyz,
  shadow: [5, 11, 22] as Xyz,
  paint: [230, 241, 255] as Xyz, // vạch sơn, chữ số và đèn mép đường băng
  lamp: [255, 188, 118] as Xyz, // đèn natri, ngả cam để không lẫn màu Cảnh báo
  threshold: [70, 235, 150] as Xyz, // đèn thềm đường băng
}
const DAY_SHADOW: Xyz = [150, 164, 184] // bóng đổ trên nền sáng
const lightRgb = (kind: RunwayLight['kind']): Xyz =>
  kind === 'threshold' ? SCENE.threshold : kind === 'edge' ? SCENE.paint : SCENE.lamp

const metersFrom = ([lon, lat]: LonLat) => ({
  coordinateSystem: 'meter-offsets' as const,
  coordinateOrigin: [lon, lat, 0] as Xyz,
})

const flat = { depthCompare: 'always' as const } // lớp sát đất: vẽ theo thứ tự, không tranh độ sâu

// ánh sáng cộng dồn lên nền, không ghi độ sâu nên không che gì
const additive = {
  ...flat,
  depthWriteEnabled: false,
  blendColorSrcFactor: 'src-alpha' as const,
  blendColorDstFactor: 'one' as const,
  blendAlphaSrcFactor: 'zero' as const,
  blendAlphaDstFactor: 'one' as const,
}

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
    // vạch dẫn vào chỗ đỗ: từ mũi máy bay chạy lùi ra đường lăn
    leadIns: stands.map(({ x, y, heading_deg, scale }): Point2[] => {
      const [ux, uy] = modelMatrix(heading_deg, scale)
      return [
        [x + ux * 20, y + uy * 20],
        [x - ux * 42, y - uy * 42],
      ]
    }),
    glows: [
      ...stands.map((s): Glow => glow(standLamp(s), 62, SCENE.lamp, 70)),
      ...props.lamps.map(([x, y]) => glow([x, y], 34, SCENE.lamp, 62)),
      ...details
        .flatMap((d) => d.lights)
        .map((l) => glow(fromAnchor(airport.anchor, l.position), 13, lightRgb(l.kind), 120)),
    ],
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
export function airportGround(airport: Airport, day = false): Layer[] {
  const data = cached(airport)
  const meters = metersFrom(airport.anchor)
  return [
    new PolygonLayer<Airport['aprons'][number]>({
      id: 'airport-aprons',
      data: airport.aprons,
      getPolygon: (d) => d.polygon,
      getFillColor: tokenRgb('scene-apron'),
      stroked: false,
      parameters: flat,
    }),
    new PathLayer<Airport['taxiways'][number]>({
      id: 'airport-taxiways',
      data: airport.taxiways,
      getPath: (d) => d.path,
      getColor: tokenRgb('scene-taxiway'),
      getWidth: 18,
      widthMinPixels: 1,
      jointRounded: true,
      parameters: flat,
    }),
    new PathLayer<Runway>({
      id: 'airport-runways',
      data: airport.runways,
      getPath: (d) => d.path,
      getColor: tokenRgb('scene-runway'),
      getWidth: (d) => d.width_m,
      widthMinPixels: 4,
      parameters: flat,
    }),
    new PolygonLayer<LonLat[]>({
      id: 'airport-markings',
      data: data.markings,
      getPolygon: (d) => d,
      getFillColor: [...tokenRgb('scene-marking'), 210],
      stroked: false,
      parameters: flat,
    }),
    new PathLayer<Point2[]>({
      ...meters,
      id: 'airport-lead-ins',
      data: data.leadIns,
      getPath: (d) => d,
      getColor: blend('line', 'warning', 0.45),
      getWidth: 0.7,
      parameters: flat,
    }),
    // đèn sân đỗ, đèn phố, đèn đường băng: chung một lớp để chỉ tốn một lệnh vẽ
    new GlowLayer<Glow>({
      ...meters,
      id: 'airport-glows',
      data: data.glows,
      getPosition: (d) => d.position,
      getRadius: (d) => d.radius_m,
      radiusMinPixels: 2.5,
      getFillColor: (d) => d.color,
      parameters: additive,
    }),
    new ScatterplotLayer<RunwayLight>({
      id: 'airport-lights',
      data: data.lights,
      getPosition: (d) => d.position,
      getRadius: 1.3,
      radiusMinPixels: 0.8,
      getFillColor: (d) => (day ? tokenRgb('scene-light') : lightRgb(d.kind)),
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
      getColor: tokenRgb('scene-marking'),
      fontWeight: 700,
      parameters: flat,
    }),
  ]
}

// Khối nổi: nhà ga, hangar, đài và máy bay đỗ nằm trong airport.glb (scripts/build_airport.py);
// nhà xung quanh chỉ dựng khối thấp, mờ
export function airportSolids(airport: Airport, day = false): Layer[] {
  const fill: Record<'inside' | 'outside', [number, number, number, number]> = {
    inside: [...tokenRgb('scene-block'), 240],
    outside: [...tokenRgb('scene-city'), 200],
  }
  const data = cached(airport)
  const meters = metersFrom(airport.anchor)
  const shadow = {
    getColor: day ? DAY_SHADOW : SCENE.shadow,
    _lighting: 'flat' as const,
    parameters: { depthCompare: 'always' as const, depthWriteEnabled: false },
  }
  const fixedShadow = shadowMatrix(0)
  const fixedModel = modelMatrix(0)
  return [
    new PolygonLayer<Building>({
      id: 'airport-buildings',
      data: data.blocks,
      extruded: true,
      getPolygon: (d) => d.polygon,
      getElevation: (d) => d.height_m,
      getFillColor: (d) => fill[d.kind as 'inside' | 'outside'],
      // khối dựng sáng hơn mô hình dưới cùng một nguồn sáng, nên hạ độ phản xạ
      material: day
        ? { ambient: 0.27, diffuse: 0.15, shininess: 4, specularColor: [10, 14, 20] }
        : { ambient: 0.35, diffuse: 0.22, shininess: 4, specularColor: [10, 14, 20] },
    }),
    ...['airport', 'airport-bridges'].map(
      (name) =>
        new ScenegraphLayer<LonLat>({
          ...shadow,
          id: `${name}-shadow`,
          data: data.anchor,
          getPosition: (d) => d,
          scenegraph: glb(name),
          getTransformMatrix: fixedShadow,
        }),
    ),
    new ScenegraphLayer<Stand>({
      ...meters,
      ...shadow,
      id: 'aircraft-shadow',
      data: stands,
      getPosition: (d) => [d.x, d.y, 0],
      scenegraph: glb('aircraft'),
      getTransformMatrix: (d) => shadowMatrix(d.heading_deg, d.scale),
    }),
    // [tên lớp, file]: phần cố định của sân bay, gốc đặt tại anchor
    ...[
      ['airport-model', 'airport'],
      ['airport-bridges', 'airport-bridges'],
      ['airport-ribs', 'airport-ribs'],
    ].map(
      ([id, name]) =>
        new PaintedScenegraphLayer<LonLat>({
          day,
          id,
          data: data.anchor,
          getPosition: (d) => d,
          scenegraph: glb(name),
          getTransformMatrix: fixedModel,
          _lighting: 'pbr',
        }),
    ),
    // một mô hình (máy bay và xe phục vụ quanh nó) vẽ lặp ở mọi chỗ đỗ
    new PaintedScenegraphLayer<Stand>({
      ...meters,
      day,
      id: 'aircraft',
      data: stands,
      getPosition: (d) => [d.x, d.y, 0],
      scenegraph: glb('aircraft'),
      getTransformMatrix: (d) => modelMatrix(d.heading_deg, d.scale),
      _lighting: 'pbr',
    }),
    new PaintedScenegraphLayer<number[]>({
      ...meters,
      day,
      id: 'trees',
      data: props.trees,
      getPosition: ([x, y]) => [x, y, 0],
      scenegraph: glb('tree'),
      // xoay và cỡ suy từ tọa độ để cây không giống hệt nhau
      getTransformMatrix: ([x, y]) => modelMatrix(x * 67, 0.8 + (Math.abs(y) % 5) * 0.12),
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

// Tháp cao 25 m chỉ còn vài điểm ảnh khi nhìn cả sân bay: ở xa phóng to để giữ cỡ trên màn hình,
// lại gần thì về đúng tỉ lệ
export function gnbScale(zoom: number | null) {
  if (zoom === null) return 1
  return Math.min(GNB_SCALE.max, Math.max(1, 2 ** (GNB_SCALE.true_size_zoom - zoom)))
}

const GNB_HEADING_DEG = 20 // xoay cho thấy hai mặt tháp và hai sector ở góc camera của video
const GNB_MODEL_HEIGHT_M = 25 // độ cao tâm ăng-ten trong gnb-tower.glb

export function gnbTower(meta: Meta, meters: MeterProps, zoom: number | null, day = false): Layer[] {
  const [gx, gy, gz] = meta.gnb_m
  const base = {
    ...meters,
    data: [meta.gnb_m],
    getPosition: [gx, gy, 0] as Xyz,
    scenegraph: glb('gnb-tower'),
    sizeScale: (gnbScale(zoom) * gz) / GNB_MODEL_HEIGHT_M,
  }
  return [
    new GlowLayer<Xyz>({
      ...meters,
      id: 'gnb-glow',
      data: base.data,
      getPosition: base.getPosition,
      getRadius: 34 * base.sizeScale,
      getFillColor: [...tokenRgb('accent'), 130],
      parameters: additive,
      updateTriggers: { getRadius: base.sizeScale },
    }),
    new ScenegraphLayer<Xyz>({
      ...base,
      id: 'gnb-shadow',
      getTransformMatrix: shadowMatrix(GNB_HEADING_DEG),
      getColor: day ? DAY_SHADOW : SCENE.shadow,
      _lighting: 'flat',
      parameters: { depthCompare: 'always', depthWriteEnabled: false },
    }),
    new PaintedScenegraphLayer<Xyz>({
      ...base,
      day,
      id: 'gnb-tower',
      getTransformMatrix: modelMatrix(GNB_HEADING_DEG),
      _lighting: 'pbr',
    }),
  ]
}

// Trạm thu, thiết bị phát và hành lang lấy từ meta.json của lần chạy
export function runSolids(
  meta: Meta,
  meters: MeterProps,
  showCorridor: boolean,
  target: Xyz | null,
  zoom: number | null = null,
): Layer[] {
  const [gx, gy, gz] = meta.gnb_m
  const antenna: Xyz = [gx, gy, gz * gnbScale(zoom)] // tâm ăng-ten của tháp đang vẽ
  const ues = (meta.ues_m ?? []).map((p, i) => ({ text: `Thiết bị phát ${i + 1}`, position: p }))
  // đường tín hiệu minh họa: thiết bị phát → mục tiêu → trạm; không phải số đo
  const links: Xyz[][] = target ? [...ues.map((u) => [u.position, target]), [target, antenna]] : []
  const corridors = showCorridor ? meta.zones.map(corridorShape).filter((c) => c !== null) : []
  return [
    new ScatterplotLayer<Xyz>({
      ...meters,
      id: 'gnb-head',
      data: [[gx, gy, antenna[2] * 1.2]], // đỉnh cột thu lôi, không che ăng-ten
      getPosition: (d) => d,
      getRadius: 5,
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
      background: true,
      getBackgroundColor: [...tokenRgb('surface'), 200],
      backgroundPadding: [5, 2],
      parameters: flat,
    }),
    new TextLayer<{ text: string; position: Xyz }>({
      ...meters,
      id: 'gnb-label',
      data: [{ text: 'Trạm 5G', position: [gx, gy, antenna[2] * 0.55] }],
      getPosition: (d) => d.position,
      getText: (d) => d.text,
      getColor: tokenRgb('accent'),
      getSize: 15,
      fontWeight: 700,
      // bên phải tháp: phía trên bị nhãn UAV đè, bên trái bị đường tín hiệu cắt ngang
      getTextAnchor: 'start',
      getPixelOffset: [24, 0],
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
