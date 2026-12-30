/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { describe, expect, it, vi } from 'vitest'
import { Meta, SCHEMA_VERSION } from '../data/schema'
import { airportSolids, corridorShape, runwayDesignators, type Airport } from './airport'
import data from './tsn-airport.json'

const airport = data as unknown as Airport

vi.mock('./colors', () => ({ tokenRgb: () => [0, 0, 0] }))

describe('ký hiệu đầu đường băng', () => {
  // đầu phía tây nhìn sang đông đông bắc nên mang số 07, đầu kia mang số 25
  const westToEast: [number, number][] = [
    [106.637, 10.815],
    [106.663, 10.8248],
  ]

  it('đặt 07 ở đầu tây, 25 ở đầu đông, dù đường đi theo chiều nào', () => {
    for (const path of [westToEast, [...westToEast].reverse()]) {
      const marks = runwayDesignators({ ref: '07L/25R', width_m: 46, path })
      const west = marks.reduce((a, b) => (a.position[0] < b.position[0] ? a : b))
      expect(marks).toHaveLength(2)
      expect(west.text).toBe('07L')
    }
  })

  it('báo lỗi khi ký hiệu không khớp hướng đường băng', () => {
    expect(() => runwayDesignators({ ref: '18/36', width_m: 46, path: westToEast })).toThrow(/18\/36/)
  })
})

describe('hành lang 3D', () => {
  const zone = {
    id: 'C',
    name: 'Hành lang',
    kind: 'corridor' as const,
    polygon_m: [
      [0, 0],
      [1, 0],
      [1, 1],
      [0, 0],
    ] as [number, number][],
    runway_endpoints_m: [
      [0, 0],
      [1000, 0],
    ] as [[number, number], [number, number]],
    half_width_m: 140,
    extension_m: 3000,
    slope_deg: 3,
    safety_margin_m: 150,
  }

  it('trần phẳng trên đường băng, dốc lên ở hai đầu theo đúng tham số', () => {
    const points = corridorShape(zone)!.faces.flat()
    const at = (x: number) => points.filter((p) => Math.abs(p[0] - x) < 1e-6)
    const top = 150 + 3000 * Math.tan((3 * Math.PI) / 180)
    expect(at(0).every((p) => p[2] === 150)).toBe(true)
    expect(at(1000).every((p) => p[2] === 150)).toBe(true)
    expect(at(-3000)[0][2]).toBeCloseTo(top)
    expect(at(4000)[0][2]).toBeCloseTo(top)
    expect(Math.max(...points.map((p) => Math.abs(p[1])))).toBeCloseTo(140)
  })

  it('không dựng khi vùng không có tham số 3D', () => {
    const { id, name, kind, polygon_m } = zone
    expect(corridorShape({ id, name, kind, polygon_m })).toBeNull()
  })
})

describe('hợp đồng meta.json', () => {
  const meta = {
    schema_version: SCHEMA_VERSION,
    mock: true,
    run_id: 'r',
    scenario_name: 's',
    duration_s: 1,
    cpi_s: 0.32,
    n_cpi: 1,
    origin: { lat_deg: 10.8, lon_deg: 106.6 },
    gnb_m: [0, 0, 25],
    zones: [
      {
        id: 'C',
        name: 'c',
        kind: 'corridor',
        polygon_m: [
          [0, 0],
          [1, 0],
          [1, 1],
          [0, 0],
        ],
      },
    ],
    files: { tracks: 't.json', alerts: 'a.json' },
  }

  it('giữ ues_m và tham số hành lang khi có', () => {
    const parsed = Meta.parse({
      ...meta,
      ues_m: [[-240, 0, 2]],
      zones: [{ ...meta.zones[0], half_width_m: 140, extension_m: 3000, slope_deg: 3, safety_margin_m: 150, runway_endpoints_m: [[0, 0], [1, 0]] }],
    })
    expect(parsed.ues_m).toEqual([[-240, 0, 2]])
    expect(parsed.zones[0].half_width_m).toBe(140)
  })

  it('từ chối khi tham số hành lang chỉ có một phần', () => {
    expect(() => Meta.parse({ ...meta, zones: [{ ...meta.zones[0], half_width_m: 140 }] })).toThrow()
  })
})

describe('dữ liệu sân bay trích từ OSM', () => {
  it('có hai đường băng, ba nhà ga dân dụng và đài kiểm soát', () => {
    expect(airport.runways.map((r) => r.ref).sort()).toEqual(['07L/25R', '07R/25L'])
    const names = airport.buildings.map((b) => b.name ?? '').join(' ')
    for (const t of ['T1', 'T2', 'T3']) expect(names).toContain(t)
    expect(airport.towers.length).toBeGreaterThan(0)
    expect(airport.source).toContain('OpenStreetMap')
  })

  it('ký hiệu đặt được trên cả hai đường băng thật', () => {
    expect(airport.runways.flatMap(runwayDesignators).map((d) => d.text).sort()).toEqual([
      '07L',
      '07R',
      '25L',
      '25R',
    ])
  })
})

describe('khối 3D của sân bay', () => {
  it('nhà ga, hangar, đài lấy từ mô hình; chỉ nhà xung quanh còn dựng khối', () => {
    const layers = airportSolids(airport)
    const model = layers.find((l) => l.id === 'airport-model')!
    expect(model.props.data).toEqual([airport.anchor])
    const blocks = layers.find((l) => l.id === 'airport-buildings')!
    const kinds = new Set((blocks.props.data as Airport['buildings']).map((b) => b.kind))
    expect([...kinds].sort()).toEqual(['inside', 'outside'])
  })
})

describe('gân mái nhà ga', () => {
  // miếng gân úp xuống thì bắt sáng sai, mái nhìn thành nét đứt
  it('mọi tam giác đều quay mặt lên trên', () => {
    const file = readFileSync(new URL('../../public/airport/airport-ribs.glb', import.meta.url))
    const jsonLength = file.readUInt32LE(12)
    const gltf = JSON.parse(file.subarray(20, 20 + jsonLength).toString('utf8'))
    const bin = file.subarray(28 + jsonLength)
    const read = (index: number) => {
      const accessor = gltf.accessors[index]
      const view = gltf.bufferViews[accessor.bufferView]
      const start = (view.byteOffset ?? 0) + (accessor.byteOffset ?? 0)
      if (accessor.componentType === 5126)
        return Array.from({ length: accessor.count * 3 }, (_, i) => bin.readFloatLE(start + i * 4))
      const size = accessor.componentType === 5123 ? 2 : 4
      return Array.from({ length: accessor.count }, (_, i) =>
        size === 2 ? bin.readUInt16LE(start + i * 2) : bin.readUInt32LE(start + i * 4),
      )
    }
    let down = 0
    let total = 0
    for (const mesh of gltf.meshes)
      for (const primitive of mesh.primitives) {
        const p = read(primitive.attributes.POSITION)
        const index = read(primitive.indices)
        for (let t = 0; t < index.length; t += 3) {
          const [a, b, c] = [index[t] * 3, index[t + 1] * 3, index[t + 2] * 3]
          // thành phần Y (trục đứng của glTF) của (b − a) × (c − a)
          const y = (p[b + 2] - p[a + 2]) * (p[c] - p[a]) - (p[b] - p[a]) * (p[c + 2] - p[a + 2])
          total++
          if (y < 0) down++
        }
      }
    expect(total).toBeGreaterThan(100)
    expect(down).toBe(0)
  })
})
