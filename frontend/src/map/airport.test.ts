/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { describe, expect, it, vi } from 'vitest'
import { Meta, SCHEMA_VERSION } from '../data/schema'
import {
  airportSolids,
  corridorShape,
  gnbScale,
  modelMatrix,
  runwayDesignators,
  runwayDetails,
  shadowMatrix,
  stands,
  type Airport,
} from './airport'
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

// đọc hình học trong file .glb, tách tam giác theo tên màu (UV chọn ô trong bảng màu)
function readGlb(name: string) {
  const file = readFileSync(new URL(`../../public/airport/${name}.glb`, import.meta.url))
  const jsonLength = file.readUInt32LE(12)
  const gltf = JSON.parse(file.subarray(20, 20 + jsonLength).toString('utf8'))
  const bin = file.subarray(28 + jsonLength)
  const read = (index: number): number[] => {
    const accessor = gltf.accessors[index]
    const view = gltf.bufferViews[accessor.bufferView]
    const start = (view.byteOffset ?? 0) + (accessor.byteOffset ?? 0)
    const width = { SCALAR: 1, VEC2: 2, VEC3: 3 }[accessor.type as 'SCALAR' | 'VEC2' | 'VEC3']
    const at = (i: number) => {
      if (accessor.componentType === 5126) return bin.readFloatLE(start + i * 4)
      return accessor.componentType === 5123
        ? bin.readUInt16LE(start + i * 2)
        : bin.readUInt32LE(start + i * 4)
    }
    return Array.from({ length: accessor.count * width }, (_, i) => at(i))
  }
  const [mesh] = gltf.meshes
  const [{ attributes, indices }] = mesh.primitives
  const colors: string[] = mesh.extras.colors
  const [positions, normals, uv] = [attributes.POSITION, attributes.NORMAL, attributes.TEXCOORD_0].map(read)
  const index = read(indices)
  const byColor = new Map<string, number[]>()
  for (let t = 0; t < index.length; t += 3) {
    const color = colors[Math.floor(uv[index[t] * 2] * colors.length)]
    if (!byColor.has(color)) byColor.set(color, [])
    byColor.get(color)!.push(index[t], index[t + 1], index[t + 2])
  }
  const primitives = [...byColor].map(([color, own]) => ({ color, positions, normals, index: own }))
  return { bytes: file.length, drawCalls: gltf.meshes.length * mesh.primitives.length, primitives }
}

type Primitive = ReturnType<typeof readGlb>['primitives'][number]

// pháp tuyến theo chiều quấn (b − a) × (c − a) của từng tam giác; trục Y của glTF là trục đứng
function faceNormals({ positions: p, index }: Primitive) {
  const out: { normal: [number, number, number]; corners: number[] }[] = []
  for (let t = 0; t < index.length; t += 3) {
    const corners = [index[t] * 3, index[t + 1] * 3, index[t + 2] * 3]
    const [a, b, c] = corners
    const [u, v] = [b, c].map((k) => [0, 1, 2].map((i) => p[k + i] - p[a + i]))
    out.push({
      normal: [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]],
      corners,
    })
  }
  return out
}

const heights = (parts: Primitive[]) =>
  parts.flatMap((p) => p.index.map((i) => p.positions[i * 3 + 1]))

const MODELS = [
  'airport',
  'airport-bridges',
  'airport-ribs',
  'aircraft',
  'gnb-tower',
  'tree',
]

describe('mô hình .glb', () => {
  it.each(MODELS)('%s: dưới trần 1024 KB, pháp tuyến cùng phía với mặt tam giác', (name) => {
    const { bytes, drawCalls, primitives } = readGlb(name)
    expect(drawCalls).toBe(1) // nhiều lệnh vẽ làm cảnh tụt dưới 60 khung/giây
    expect(bytes).toBeLessThan(1024 * 1024)
    let wrong = 0
    for (const primitive of primitives)
      for (const { normal, corners } of faceNormals(primitive)) {
        const area = Math.hypot(...normal)
        if (area < 1e-4) continue // tam giác suy biến không có hướng
        const mean = [0, 1, 2].map((i) =>
          corners.reduce((sum, k) => sum + primitive.normals[k + i], 0),
        )
        if (normal[0] * mean[0] + normal[1] * mean[1] + normal[2] * mean[2] <= 0) wrong++
      }
    expect(wrong).toBe(0)
  })

  // miếng gân hay mái úp xuống thì bắt sáng sai, mái nhìn thành nét đứt
  it.each([
    ['airport-ribs', ['rib', 'skylight']],
    ['airport', ['roof', 'hangar_roof']],
  ])('%s: mọi tam giác của mái đều không úp xuống', (name, materials) => {
    const parts = readGlb(name).primitives.filter((p) => materials.includes(p.color))
    expect(parts).toHaveLength(materials.length)
    const faces = parts.flatMap(faceNormals)
    expect(faces.length).toBeGreaterThan(100)
    // diềm mái là mặt đứng, thành phần đứng xấp xỉ 0
    const down = faces.filter(({ normal }) => normal[1] < -1e-3 * Math.hypot(...normal))
    expect(down).toHaveLength(0)
  })

  it('tháp trạm 5G đứng trên mặt đất, tấm ăng-ten ở độ cao 25 m', () => {
    const { primitives } = readGlb('gnb-tower')
    expect(Math.min(...heights(primitives))).toBeCloseTo(0, 1)
    const faces = primitives.filter((p) => p.color === 'panel')
    expect(heights(faces).some((y) => y > 26 && y < 27)).toBe(true)
    expect(heights(faces).some((y) => y > 23 && y < 24)).toBe(true)
  })

  it('bánh máy bay chạm đất, mũi hướng +x', () => {
    const { primitives } = readGlb('aircraft')
    expect(Math.min(...heights(primitives))).toBeCloseTo(0, 1)
    const xs = primitives
      .filter((p) => p.color === 'tail')
      .flatMap((p) => p.index.filter((i) => p.positions[i * 3 + 1] > 8).map((i) => p.positions[i * 3]))
    expect(Math.max(...xs)).toBeLessThan(0) // cánh đuôi đứng ở phía −x
  })
})

describe('chỗ đỗ máy bay', () => {
  it('không máy bay nào chồng lên nhau', () => {
    expect(stands.length).toBeGreaterThan(20)
    for (const [i, a] of stands.entries())
      for (const b of stands.slice(i + 1))
        expect(Math.hypot(a.x - b.x, a.y - b.y)).toBeGreaterThan(17.5 * (a.scale + b.scale))
  })

  it('ma trận quay mũi theo heading, bóng nằm sát đất', () => {
    const north = modelMatrix(90, 2)
    expect(north[0]).toBeCloseTo(0)
    expect(north[1]).toBeCloseTo(2) // mũi (+x của glTF) chỉ về bắc
    expect(north[6]).toBe(2) // +y của glTF thành trục cao
    const shadow = shadowMatrix(90, 2)
    expect([shadow[2], shadow[6], shadow[10]]).toEqual([0, 0, 0])
  })
})

describe('đèn đường băng', () => {
  it('có hàng đèn thềm ngang ở đúng hai đầu và đèn tiếp cận nằm ngoài đường băng', () => {
    const runway = {
      ref: '09/27',
      width_m: 46,
      path: [
        [106.64, 10.8],
        [106.66, 10.8],
      ] as [number, number][],
    }
    const { lights } = runwayDetails(runway)
    const at = (kind: string) => lights.filter((l) => l.kind === kind).map((l) => l.position[0])
    expect(at('threshold').filter((x) => x < 106.64)).toHaveLength(11)
    expect(at('threshold').filter((x) => x > 106.66)).toHaveLength(11)
    expect(at('approach').every((x) => x < 106.64 || x > 106.66)).toBe(true)
  })
})

describe('cỡ tháp trạm 5G', () => {
  it('đúng tỉ lệ khi lại gần, phóng to có giới hạn khi ở xa', () => {
    expect(gnbScale(null)).toBe(1)
    expect(gnbScale(18)).toBe(1)
    expect(gnbScale(16.5)).toBeCloseTo(2)
    expect(gnbScale(12)).toBe(4)
  })
})
