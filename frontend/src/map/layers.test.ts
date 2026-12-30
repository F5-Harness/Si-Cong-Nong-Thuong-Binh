import { expect, test, vi } from 'vitest'
import { makeFixture } from '../data/fixtures'
import { trackStates } from '../data/select'
import type { Airport } from './airport'
import { buildLayers } from './layers'
import data from './tsn-airport.json'

// token màu đọc từ CSS lúc chạy, ở đây không có trang
// mỗi mức một màu giả khác nhau để kiểm được lớp nào dùng token nào
vi.mock('./colors', () => ({
  tokenRgb: (name: string) =>
    name === 'warning' ? [1, 1, 1] : name === 'danger' ? [2, 2, 2] : [0, 0, 0],
}))

const run = makeFixture(1)
const states = trackStates(run, 30)
const layers = (tilted: boolean) =>
  buildLayers(run, states, null, () => {}, null, () => {}, tilted)
const find = (tilted: boolean, id: string) => layers(tilted).find((l) => l.id === id)!

test('nhìn từ trên xuống thì ẩn đường gióng, nghiêng thì hiện', () => {
  for (const id of ['drop-lines', 'shadows']) {
    expect(find(false, id).props.visible).toBe(false)
    expect(find(true, id).props.visible).toBe(true)
  }
})

test('nhãn mục tiêu mất dấu ghi thời điểm cuối còn thấy', () => {
  const [state] = states
  const [layer] = buildLayers(run, [{ ...state, lost: true, seen_s: 30 }], null, () => {}, null, () => {}, false)
    .filter((l) => l.id === 'labels')
  const { getText, data } = layer.props as unknown as {
    getText: (s: typeof state) => string
    data: (typeof state)[]
  }
  expect(getText(data[0])).toBe('UAV-01 · mất dấu từ 00:30')
})

test('đường gióng nối mặt đất với đúng độ cao của UAV', () => {
  const { props } = find(true, 'drop-lines') as unknown as {
    props: {
      getSourcePosition: (s: (typeof states)[number]) => number[]
      getTargetPosition: (s: (typeof states)[number]) => number[]
    }
  }
  const [x, y, z] = states[0].position
  expect(z).toBeGreaterThan(0)
  expect(props.getSourcePosition(states[0])).toEqual([x, y, 0])
  expect(props.getTargetPosition(states[0])).toEqual([x, y, z])
})

test('hành lang mặc định chỉ là đường viền mờ, bật lên mới tô nền và dựng trần 3D', () => {
  const corridor = {
    id: 'C',
    name: 'Hành lang',
    kind: 'corridor' as const,
    polygon_m: run.meta.zones[0].polygon_m,
    runway_endpoints_m: [
      [0, 0],
      [1000, 0],
    ] as [[number, number], [number, number]],
    half_width_m: 140,
    extension_m: 3000,
    slope_deg: 3,
    safety_margin_m: 150,
  }
  const withCorridor = { ...run, meta: { ...run.meta, zones: [corridor] } }
  const build = (show: boolean) =>
    buildLayers(withCorridor, states, null, () => {}, null, () => {}, true, null, show)
  const alpha = (show: boolean, prop: 'getFillColor' | 'getLineColor') => {
    const zones = build(show).find((l) => l.id === 'zones')!.props as unknown as Record<
      string,
      (z: typeof corridor) => number[]
    >
    return zones[prop](corridor)[3]
  }
  const faces = (show: boolean) =>
    (build(show).find((l) => l.id === 'corridor-ceiling')!.props.data as unknown[]).length

  expect(alpha(false, 'getFillColor')).toBe(0)
  expect(alpha(false, 'getLineColor')).toBeLessThan(80)
  expect(faces(false)).toBe(0)
  expect(alpha(true, 'getFillColor')).toBeGreaterThan(0)
  expect(faces(true)).toBe(3)
})

test('sân bay được nạp sẵn ở góc phẳng nhưng chỉ hiện khi nghiêng', () => {
  const airport = data as unknown as Airport
  for (const tilted of [false, true]) {
    const model = buildLayers(run, states, null, () => {}, null, () => {}, tilted, airport).find(
      (l) => l.id === 'airport-model',
    )!
    expect(model.props.visible).toBe(tilted)
  }
})

test('góc 3D nối thiết bị phát, mục tiêu đang chọn và trạm; mất dấu thì không nối', () => {
  const [state] = states
  const meta = { ...run.meta, ues_m: [[-240, 0, 2]] as [number, number, number][] }
  const links = (lost: boolean) =>
    buildLayers({ ...run, meta }, [{ ...state, lost }], state.id, () => {}, null, () => {}, true)
      .find((l) => l.id === 'signal-path')!.props.data as unknown[]
  expect(links(false)).toEqual([
    [meta.ues_m[0], state.position],
    [state.position, meta.gnb_m],
  ])
  expect(links(true)).toEqual([])
})

type Accessor = (s: (typeof states)[number]) => unknown
const layerProps = (all: typeof states, selected: string | null, tilted: boolean, id: string) =>
  buildLayers(run, all, selected, () => {}, null, () => {}, tilted).find((l) => l.id === id)!
    .props as unknown as Record<string, Accessor> & { data: typeof states }

test('góc 3D phóng to dấu UAV và thêm viền; góc phẳng giữ nguyên cỡ', () => {
  const [state] = states
  const size = (tilted: boolean, selected: string | null) =>
    layerProps([state], selected, tilted, 'uavs').getSize(state)
  expect([size(false, null), size(false, state.id)]).toEqual([22, 30])
  expect([size(true, null), size(true, state.id)]).toEqual([30, 40])
  expect(layerProps([state], null, true, 'uavs').outlineWidth).toBeGreaterThan(0)
  expect(layerProps([state], null, false, 'uavs').outlineWidth).toBe(0)
})

test('nhãn 3D chỉ thêm độ cao, không thêm dòng lý do để khỏi che cảnh', () => {
  const [state] = states
  const inside = {
    ...state,
    position: [0, 0, 117.4] as [number, number, number],
    current: { ...state.current, level: 'danger' as const, zone_kind: 'corridor' as const, distance_m: 0 },
  }
  const text = (selected: string | null, tilted: boolean) =>
    layerProps([inside], selected, tilted, 'labels').getText(inside)
  expect(text(null, true)).toBe(`${state.id} · cao 117 m`)
  expect(text(state.id, true)).toBe(`${state.id} · cao 117 m`)
  expect(text(state.id, false)).toBe(state.id)
})

test('góc 3D ẩn nhãn UAV mất dấu trừ khi đang chọn', () => {
  const lost = { ...states[0], lost: true }
  const count = (selected: string | null, tilted: boolean) =>
    layerProps([lost], selected, tilted, 'labels').data.length
  expect([count(null, false), count(null, true), count(lost.id, true)]).toEqual([1, 0, 1])
})

test('góc 3D không tô đỏ vùng cấm, chỉ giữ viền', () => {
  const zone = run.meta.zones[0]
  const fill = (tilted: boolean) =>
    (layerProps(states, null, tilted, 'zones').getFillColor as unknown as (z: typeof zone) => number[])(zone)[3]
  expect(fill(true)).toBe(0)
  expect(fill(false)).toBeGreaterThan(0)
})

test('lúc mới tải, sân bay được vẽ vô hình một lượt để lần bấm 3D đầu không đứng hình', () => {
  const airport = data as unknown as Airport
  const model = buildLayers(run, states, null, () => {}, null, () => {}, false, airport, false, true)
    .find((l) => l.id === 'airport-model')!
  expect([model.props.visible, model.props.opacity]).toEqual([true, 0])
})

test('màu vùng theo mức mà vùng gây ra: cấm bay vàng, hành lang và vùng một lớp đỏ', () => {
  const zone = run.meta.zones[0]
  const rgb = (kind?: 'no_fly' | 'corridor') =>
    (layerProps(states, null, false, 'zones').getLineColor as unknown as (z: typeof zone) => number[])({
      ...zone,
      kind,
    }).slice(0, 3)
  expect(rgb('no_fly')).toEqual([1, 1, 1])
  expect(rgb('corridor')).toEqual([2, 2, 2])
  // vùng một lớp (mock): vào vùng là Khẩn
  expect(rgb(undefined)).toEqual([2, 2, 2])
})

test('đổi giao diện thì mọi lớp phải tính lại màu', () => {
  for (const theme of ['light', 'dark'] as const) {
    const all = buildLayers(run, states, null, () => {}, null, () => {}, true, null, true, false, theme)
    expect(all.length).toBeGreaterThan(0)
    for (const layer of all) expect(layer.props.updateTriggers.all, layer.id).toBe(theme)
  }
})

test('nhãn hiện cả cho mức Cảnh báo, để không nhầm với mục mất dấu đứng gần', () => {
  const warned = { ...states[0], current: { ...states[0].current, level: 'warning' as const } }
  expect(layerProps([warned], null, false, 'labels').data).toHaveLength(1)
  expect(layerProps([warned], null, true, 'labels').data).toHaveLength(0)
})

test('mục mất dấu chỉ còn viền xám: hình rỗng theo mức, không tô màu mức', () => {
  const lost = { ...states[0], lost: true, current: { ...states[0].current, level: 'warning' as const } }
  expect(layerProps([lost], null, false, 'uavs').data).toHaveLength(0)
  const ghost = layerProps([lost], null, false, 'uavs-lost')
  expect(ghost.data).toHaveLength(1)
  expect(ghost.getText(lost)).toBe('◇')
  expect(ghost.getColor).toEqual([0, 0, 0]) // token muted trong bản giả
})

test('quỹ đạo đang chọn nét 2 px, đoạn cũ mờ dần', () => {
  const state = states.find((s) => s.trail.length > 2)!
  const trail = layerProps([state], state.id, false, 'trails')
  expect(trail.getWidth(state)).toBe(2)
  const alphas = (trail.getColor(state) as number[][]).map((c) => c[3])
  expect(alphas).toHaveLength(state.trail.length)
  expect(alphas).toEqual([...alphas].sort((a, b) => a - b))
  expect(alphas.at(-1)).toBe(255)
  expect(alphas[0]).toBeLessThan(100)
})

test('bản đồ ghi Trạm 5G, và đặt tên cho vùng một lớp', () => {
  const texts = (layerProps(states, null, false, 'ring-labels').data as unknown as { text: string }[]).map((d) => d.text)
  expect(texts[0]).toBe('Trạm 5G')
  const zoneNames = layerProps(states, null, false, 'zone-labels')
  expect(zoneNames.data).toHaveLength(run.meta.zones.filter((z) => !z.kind).length)
  expect((zoneNames.getText as unknown as () => string)()).toBe('Vùng cấm (tạm)')
})

test('nền sáng: đèn đường băng đổi sang màu ban ngày', () => {
  const color = (theme: 'light' | 'dark') => {
    const all = buildLayers(run, states, null, () => {}, null, () => {}, true, data as unknown as Airport, false, false, theme)
    const lights = all.find((l) => l.id === 'airport-lights')!.props as unknown as {
      getFillColor: (d: { kind: string }) => number[]
    }
    return lights.getFillColor({ kind: 'threshold' })
  }
  expect(color('light')).not.toEqual(color('dark'))
})
