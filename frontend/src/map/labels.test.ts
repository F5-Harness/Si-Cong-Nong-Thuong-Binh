import { expect, test } from 'vitest'
import type { TrackState } from '../data/select'
import { placeLabels } from './labels'

const uav = (id: string, x: number, y: number, more: object = {}) =>
  ({ id, position: [x, y, 100], lost: false, current: { level: 'danger' }, ...more }) as unknown as TrackState
const place = (states: TrackState[], selected: string | null = null) =>
  placeLabels(states, (s) => s.id, 1, selected)

test('đứng riêng thì nhãn nằm dưới dấu UAV', () => {
  expect(place([uav('UAV-01', 0, 0)]).get('UAV-01')).toEqual([0, 24])
})

test('hai UAV gần nhau thì nhãn không đè nhau', () => {
  const offsets = place([uav('UAV-01', 0, 0), uav('UAV-02', 20, 5)])
  const [ax, ay] = offsets.get('UAV-01')!
  const [bx, by] = offsets.get('UAV-02')!
  // màn hình có trục y hướng xuống nên bắc 5 m là lên 5 px
  const apart = Math.abs(ax - (20 + bx)) >= 63 || Math.abs(ay - (by - 5)) >= 22
  expect(apart).toBe(true)
})

test('nhãn né vòng gom nằm ngay dưới dấu UAV', () => {
  const cluster = { position: [0, -24, 0] as [number, number, number], size_px: 42 }
  const offsets = placeLabels([uav('UAV-01', 0, 0)], (s) => s.id, 1, null, [cluster])
  expect(offsets.get('UAV-01')).toEqual([0, -24])
})

test('hết chỗ thì bỏ bớt nhãn, nhưng giữ mục đang chọn, mục mất dấu và mọi mục Khẩn', () => {
  const warning = { current: { level: 'warning' } }
  const urgent = Array.from({ length: 12 }, (_, i) => uav(`UAV-K${i}`, i, 0))
  const others = Array.from({ length: 12 }, (_, i) => uav(`UAV-C${i}`, i, 0, warning))
  const crowd = [...others, ...urgent, uav('UAV-MAT', 3, 0, { ...warning, lost: true })]
  const offsets = place(crowd, 'UAV-C11')
  expect(offsets.size).toBeLessThan(crowd.length)
  for (const { id } of urgent) expect(offsets.has(id), id).toBe(true)
  expect(offsets.has('UAV-C11')).toBe(true)
  expect(offsets.has('UAV-MAT')).toBe(true)
})
