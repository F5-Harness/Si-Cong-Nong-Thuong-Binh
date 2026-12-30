// @vitest-environment jsdom
import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import type { MapInstance } from 'react-map-gl/maplibre'
import { PRESENT_VIEW } from '../config'
import { useAirportCamera } from './useAirportCamera'

afterEach(cleanup)

const bounds: [[number, number], [number, number]] = [[106.6, 10.8], [106.7, 10.9]]
const padding = () => ({ top: 240, bottom: 200, left: 440, right: 380 })

function setup() {
  const view = { center: { lng: 106.5, lat: 10.7 }, zoom: 13, pitch: 0 }
  const map = {
    getCenter: () => view.center,
    getZoom: () => view.zoom,
    getPitch: () => view.pitch,
    getCanvasContainer: () => document.createElement('div'),
    flyTo: vi.fn(),
    easeTo: vi.fn(),
    once: vi.fn(),
    stop: vi.fn(),
  }
  const { result } = renderHook(() =>
    useAirportCamera(map as unknown as MapInstance, bounds, padding),
  )
  return { view, map, camera: () => result.current }
}

test('trình diễn: bỏ lề của bảng đã ẩn; tắt thì trả lại khung theo UAV', () => {
  const { map, camera } = setup()
  act(() => camera().present(true))
  const on = map.easeTo.mock.lastCall![0]
  expect(on.center).toEqual(PRESENT_VIEW.center)
  expect(on.padding.left).toBeLessThan(100)
  act(() => camera().present(false))
  expect(map.flyTo.mock.lastCall![0].padding.left).toBe(440)
})

test('bấm thoát 3D liên tiếp khi đang bay về vẫn về đúng chỗ cũ', () => {
  const { view, map, camera } = setup()
  act(() => camera().enter(70))
  view.pitch = 40 // đang bay, chưa về tới góc phẳng
  act(() => camera().leave())
  act(() => camera().leave())
  expect(map.easeTo.mock.lastCall![0].center).toEqual([106.5, 10.7])
  expect(map.easeTo.mock.lastCall![0].zoom).toBe(13)
})
