// @vitest-environment jsdom
import { cleanup, renderHook } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import type { MapInstance } from 'react-map-gl/maplibre'
import { useTiltedBasemap } from './useTiltedBasemap'

vi.mock('./colors', () => ({ tokenRgb: (name: string) => (name === 'scene-ground' ? [10, 20, 30] : [20, 40, 60]) }))
afterEach(cleanup)

function fakeMap() {
  const layers = [
    { id: 'background', type: 'background' },
    { id: 'aeroway-runway', type: 'line' },
    { id: 'road', type: 'line' },
    { id: 'water', type: 'fill' },
    { id: 'road-name', type: 'symbol' },
  ]
  const layout: Record<string, unknown> = {}
  const paint: Record<string, unknown> = { background: '#111111', road: '#222222', water: '#333333' }
  const handlers: Record<string, () => void> = {}
  const map = {
    on: (e: string, f: () => void) => void (handlers[e] = f),
    off: (e: string) => void delete handlers[e],
    getStyle: () => ({ layers }),
    getLayer: (id: string) => layers.find((l) => l.id === id),
    getLayoutProperty: (id: string) => layout[id],
    setLayoutProperty: (id: string, _: string, value: unknown) => void (layout[id] = value),
    getPaintProperty: (id: string) => paint[id],
    setPaintProperty: (id: string, _: string, value: unknown) => void (paint[id] = value),
  } as unknown as MapInstance
  return { map, layout, paint, handlers }
}

test('nghiêng thì ẩn chữ và đường sân bay của nền; về phẳng thì trả lại', () => {
  const { map, layout, paint } = fakeMap()
  const { rerender } = renderHook(({ tilted }) => useTiltedBasemap(map, tilted), {
    initialProps: { tilted: true },
  })
  expect(layout).toEqual({ 'aeroway-runway': 'none', 'road-name': 'none' })
  expect(paint.background).toBe('rgb(10, 20, 30)')
  // mảng tô và đường của nền chìm theo, không để lại mảng nâu
  expect(paint.water).toBe('rgb(20, 40, 60)')
  expect(paint.road).toBe('rgb(20, 40, 60)')
  rerender({ tilted: false })
  expect(layout).toEqual({ 'aeroway-runway': 'visible', 'road-name': 'visible' })
  expect(paint).toEqual({ background: '#111111', road: '#222222', water: '#333333' })
})

test('đổi style khi đang nghiêng: tô lại, về phẳng trả màu của style mới', () => {
  const { map, paint, handlers } = fakeMap()
  const { rerender } = renderHook(({ tilted }) => useTiltedBasemap(map, tilted), {
    initialProps: { tilted: true },
  })
  Object.assign(paint, { background: '#eeeeee', road: '#dddddd', water: '#cccccc' })
  handlers['style.load']()
  expect(paint.background).toBe('rgb(10, 20, 30)')
  rerender({ tilted: false })
  expect(paint).toEqual({ background: '#eeeeee', road: '#dddddd', water: '#cccccc' })
  expect(handlers).toEqual({})
})
