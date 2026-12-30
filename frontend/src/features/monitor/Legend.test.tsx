// @vitest-environment jsdom
import { cleanup, render } from '@testing-library/react'
import { afterEach, expect, test } from 'vitest'
import { makeFixture } from '../../data/fixtures'
import { Legend } from './Legend'

afterEach(cleanup)

test('chú giải màu chỉ liệt kê loại vùng đang có', () => {
  const run = makeFixture(1)
  const corridor = { ...run.meta.zones[0], id: 'C', kind: 'corridor' as const }
  const text = (zones: typeof run.meta.zones) =>
    render(<Legend run={{ ...run, meta: { ...run.meta, zones } }} />).getByTestId('chú giải').textContent
  expect(text(run.meta.zones)).not.toContain('Hành lang')
  cleanup()
  expect(text([...run.meta.zones, corridor])).toContain('Hành lang cất hạ cánh')
})

test('chú giải tô đỏ vùng một lớp, vàng vùng cấm bay', () => {
  const run = makeFixture(1)
  const mark = (kind?: 'no_fly') => {
    const zones = [{ ...run.meta.zones[0], kind }]
    const legend = render(<Legend run={{ ...run, meta: { ...run.meta, zones } }} />).getByTestId('chú giải')
    // chỉ ô màu ■ của vùng; ● ◆ ▲ ○ là ký hiệu UAV
    const colors = [...legend.querySelectorAll('[aria-hidden]')].filter((e) => e.textContent === '■').map((e) => e.className)
    cleanup()
    return colors
  }
  expect(mark(undefined)).toEqual(['text-danger'])
  expect(mark('no_fly')).toEqual(['text-warning'])
})

test('chú giải giải nghĩa ký hiệu UAV, mất dấu và vòng tầm', () => {
  const text = render(<Legend run={makeFixture(1)} />).getByTestId('chú giải').textContent
  for (const part of ['● Theo dõi', '◆ Cảnh báo', '▲ Khẩn', '○ Mất dấu', 'Vòng: khoảng cách tới Trạm 5G'])
    expect(text).toContain(part)
})
