// @vitest-environment jsdom
import { act, cleanup, render } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { makeFixture } from '../data/fixtures'
import { MapView } from './MapView'

// jsdom không có WebGL: thay bản đồ bằng thẻ rỗng, giữ lại các prop cần kiểm
const map = vi.hoisted(() => ({ onError: (() => {}) as (e: { error: Error }) => void }))
vi.mock('maplibre-gl', () => ({ setWorkerUrl: () => {} }))
vi.mock('maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url', () => ({ default: '' }))
vi.mock('@deck.gl/mapbox', () => ({ MapboxOverlay: class {} }))
vi.mock('./layers', () => ({ buildLayers: () => [] }))
vi.mock('./colors', () => ({ tokenHex: () => '#000' }))
vi.mock('react-map-gl/maplibre', () => ({
  Map: ({ children, onError }: { children: React.ReactNode; onError: typeof map.onError }) => {
    map.onError = onError
    return <div>{children}</div>
  },
  AttributionControl: ({ customAttribution }: { customAttribution?: string }) => (
    <p data-testid="nguồn">{customAttribution}</p>
  ),
  Marker: () => null,
  useControl: () => ({ setProps: () => {} }),
}))

afterEach(cleanup)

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
