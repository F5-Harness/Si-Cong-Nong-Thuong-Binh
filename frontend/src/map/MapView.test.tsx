// @vitest-environment jsdom
import { act, cleanup, render } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { makeFixture } from '../data/fixtures'
import { useTheme } from '../theme'
import { BASEMAP_URL } from './basemap'
import { sceneLighting } from './lighting'
import { MapView } from './MapView'

// jsdom không có WebGL: thay bản đồ bằng thẻ rỗng, giữ lại các prop cần kiểm
const map = vi.hoisted(() => ({
  onError: (() => {}) as (e: { error: Error }) => void,
  style: undefined as unknown,
  effects: [] as unknown[],
  layerArgs: [] as unknown[],
}))
vi.mock('maplibre-gl', () => ({ setWorkerUrl: () => {} }))
vi.mock('maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url', () => ({ default: '' }))
vi.mock('@deck.gl/mapbox', () => ({ MapboxOverlay: class {} }))
vi.mock('./layers', () => ({
  buildLayers: (...args: unknown[]) => {
    map.layerArgs = args
    return []
  },
}))
vi.mock('./colors', () => ({ tokenHex: () => '#000' }))
vi.mock('react-map-gl/maplibre', () => ({
  Map: ({
    children,
    onError,
    mapStyle,
  }: {
    children: React.ReactNode
    onError: typeof map.onError
    mapStyle: unknown
  }) => {
    map.onError = onError
    map.style = mapStyle
    return <div>{children}</div>
  },
  AttributionControl: ({ customAttribution }: { customAttribution?: string }) => (
    <p data-testid="nguồn">{customAttribution}</p>
  ),
  Marker: () => null,
  useControl: () => ({ setProps: (props: { effects: unknown[] }) => (map.effects = props.effects) }),
}))

beforeEach(() => vi.stubGlobal('fetch', () => new Promise(() => {}))) // không tải gì qua mạng
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  useTheme.setState(useTheme.getInitialState())
})

test('mất bản đồ nền vẫn ghi nguồn OpenStreetMap; có nền thì để style tự ghi, không lặp', () => {
  vi.spyOn(console, 'warn').mockImplementation(() => {})
  const { getByTestId } = render(<MapView run={makeFixture(1)} />)
  expect(getByTestId('nguồn').textContent).toBe('')
  act(() => map.onError({ error: new Error('mất mạng') }))
  expect(getByTestId('nguồn').textContent).toBe('© OpenStreetMap contributors')
})

test('chú giải màu chỉ liệt kê loại vùng đang có', () => {
  const run = makeFixture(1)
  const corridor = { ...run.meta.zones[0], id: 'C', kind: 'corridor' as const }
  const text = (zones: typeof run.meta.zones) =>
    render(<MapView run={{ ...run, meta: { ...run.meta, zones } }} />).getByTestId('chú giải').textContent
  expect(text(run.meta.zones)).not.toContain('Hành lang')
  cleanup()
  expect(text([...run.meta.zones, corridor])).toContain('Hành lang cất hạ cánh')
})

test('chú giải tô đỏ vùng một lớp, vàng vùng cấm bay', () => {
  const run = makeFixture(1)
  const mark = (kind?: 'no_fly') => {
    const zones = [{ ...run.meta.zones[0], kind }]
    const legend = render(<MapView run={{ ...run, meta: { ...run.meta, zones } }} />).getByTestId('chú giải')
    const colors = [...legend.querySelectorAll('[aria-hidden]')].map((e) => e.className)
    cleanup()
    return colors
  }
  expect(mark(undefined)).toEqual(['text-danger'])
  expect(mark('no_fly')).toEqual(['text-warning'])
})

test('bản đồ nền, đèn và lớp vẽ đổi theo giao diện', () => {
  useTheme.setState({ theme: 'light' })
  render(<MapView run={makeFixture(1)} />)
  expect(map.style).toBe(BASEMAP_URL.light)
  expect(map.effects[0]).toBe(sceneLighting.light)
  expect(map.layerArgs.at(-1)).toBe('light')
  act(() => useTheme.setState({ theme: 'dark' }))
  expect(map.style).toBe(BASEMAP_URL.dark)
  expect(map.effects[0]).toBe(sceneLighting.dark)
  expect(map.layerArgs.at(-1)).toBe('dark')
})
