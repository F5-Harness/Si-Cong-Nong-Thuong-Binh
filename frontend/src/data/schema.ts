import { z } from 'zod'
import { CONTRACT_LEVELS, toUiLevel } from './levels'

// Hợp đồng dữ liệu schema v3 do `io` giữ: docs/data-contract.md (PR #56, #61, #71).
// Đơn vị SI; toạ độ ENU (m) gốc tại `meta.origin`. Chỉ khai các cột giao diện dùng.
export const SCHEMA_VERSION = 3
export const LEVELS = ['watch', 'warning', 'danger'] as const
export type Level = (typeof LEVELS)[number]

const count = z.number().int().min(0)
const point = z.tuple([z.number(), z.number()])
const point3 = z.tuple([z.number(), z.number(), z.number()])

// Khóa 3D của hành lang (#84): có đủ cả năm hoặc không có khóa nào
const CORRIDOR_3D_KEYS = [
  'runway_endpoints_m',
  'half_width_m',
  'extension_m',
  'slope_deg',
  'safety_margin_m',
] as const

const Zone = z
  .object({
    id: z.string().min(1),
    name: z.string(),
    polygon_m: z.array(point).min(4),
    // không có `kind` là vùng một lớp như mock
    kind: z.enum(['no_fly', 'corridor']).optional(),
    runway_endpoints_m: z.tuple([point, point]).optional(),
    half_width_m: z.number().positive().optional(),
    extension_m: z.number().min(0).optional(),
    slope_deg: z.number().min(0).max(90).optional(),
    safety_margin_m: z.number().min(0).optional(),
  })
  .refine((zone) => {
    const n = CORRIDOR_3D_KEYS.filter((k) => zone[k] !== undefined).length
    return n === 0 || n === CORRIDOR_3D_KEYS.length
  }, 'hành lang 3D phải có đủ runway_endpoints_m, half_width_m, extension_m, slope_deg, safety_margin_m')

export const Meta = z.object({
  schema_version: z.literal(SCHEMA_VERSION),
  mock: z.boolean(),
  run_id: z.string(),
  scenario_name: z.string(),
  duration_s: z.number().positive(),
  cpi_s: z.number().positive(),
  n_cpi: z.number().int().positive(),
  origin: z.object({
    lat_deg: z.number().min(-90).max(90),
    lon_deg: z.number().min(-180).max(180),
  }),
  gnb_m: point3,
  ues_m: z.array(point3).optional(),
  zones: z.array(Zone).min(1),
  files: z.object({ tracks: z.string().min(1), alerts: z.string().min(1) }),
})
export type Meta = z.infer<typeof Meta>

const TrackRows = z.array(
  z.object({
    track_id: count,
    cpi: count,
    x: z.number(), // đông
    y: z.number(), // bắc
    z: z.number(), // cao
    vx: z.number(),
    vy: z.number(),
    vz: z.number(),
  }),
)

const AlertRows = z.array(
  z.object({
    cpi: count,
    t: z.number(),
    track_id: count,
    level: z.enum(CONTRACT_LEVELS),
    zone_id: z.string().min(1),
    distance_m: z.number().min(0),
  }),
)

export interface Sample {
  cpi: number
  t_s: number // cuối CPI
  x_m: number
  y_m: number
  z_m: number
  vx_mps: number
  vy_mps: number
  vz_mps: number
  level: Level
  zone_id: string // vùng quyết định mức
  zone_kind?: Meta['zones'][number]['kind']
  distance_m: number // khoảng cách ngang tới vùng zone_id
}

export interface Run {
  meta: Meta
  tracks: { id: string; samples: Sample[] }[]
}

export function parseFile<T>(schema: z.ZodType<T>, body: unknown, name: string): T {
  const parsed = schema.safeParse(body)
  if (!parsed.success) throw new Error(`${name} sai hợp đồng:\n${z.prettifyError(parsed.error)}`)
  return parsed.data
}

export function parseRun(meta: unknown, tracks: unknown, alerts: unknown): Run {
  const info = parseFile(Meta, meta, 'meta.json')
  const zones = new Map(info.zones.map((z) => [z.id, z]))
  const key = (row: { track_id: number; cpi: number }) => `track ${row.track_id}, CPI ${row.cpi}`

  const pending = new Map<string, z.infer<typeof AlertRows>[number]>()
  for (const alert of parseFile(AlertRows, alerts, 'alerts.json')) {
    if (!zones.has(alert.zone_id)) {
      throw new Error(`alerts.json: zone_id "${alert.zone_id}" không có trong meta.zones`)
    }
    if (pending.has(key(alert))) throw new Error(`alerts.json: trùng dòng ${key(alert)}`)
    pending.set(key(alert), alert)
  }

  const byTrack = new Map<number, Sample[]>()
  for (const row of parseFile(TrackRows, tracks, 'tracks.json')) {
    const alert = pending.get(key(row))
    if (!alert) throw new Error(`Không có alert riêng cho dòng ${key(row)} của tracks.json`)
    pending.delete(key(row))
    const samples = byTrack.get(row.track_id) ?? []
    byTrack.set(row.track_id, samples)
    samples.push({
      cpi: row.cpi,
      t_s: alert.t,
      x_m: row.x,
      y_m: row.y,
      z_m: row.z,
      vx_mps: row.vx,
      vy_mps: row.vy,
      vz_mps: row.vz,
      level: toUiLevel(alert.level),
      zone_id: alert.zone_id,
      zone_kind: zones.get(alert.zone_id)?.kind,
      distance_m: alert.distance_m,
    })
  }
  const [orphan] = pending.keys()
  if (orphan) throw new Error(`alerts.json có dòng ${orphan} nhưng tracks.json không có`)

  return {
    meta: info,
    tracks: [...byTrack]
      .sort(([a], [b]) => a - b)
      .map(([id, samples]) => ({
        id: `UAV-${String(id + 1).padStart(2, '0')}`,
        samples: samples.sort((a, b) => a.cpi - b.cpi),
      })),
  }
}
