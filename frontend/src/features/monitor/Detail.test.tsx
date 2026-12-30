// @vitest-environment jsdom
import { cleanup, render } from '@testing-library/react'
import { afterEach, expect, test } from 'vitest'
import { makeFixture } from '../../data/fixtures'
import { trackStates } from '../../data/select'
import { TargetList } from '../targets/TargetList'
import { Detail } from './Detail'

afterEach(cleanup)

const [state] = trackStates(makeFixture(1), 30)
const show = (distance_m: number, level: 'warning' | 'danger') =>
  render(
    <Detail
      cpi_s={0.5}
      target={{ ...state, current: { ...state.current, distance_m, level, zone_kind: 'corridor' } }}
    />,
  ).container.textContent

test('đã ở trong vùng thì nói bằng chữ, không ghi "0 m"', () => {
  const text = show(0, 'danger')
  expect(text).toContain('Đã ở trong hành lang cất hạ cánh')
  expect(text).not.toContain('Cách hành lang')
})

test('ngoài vùng, hoặc ở trên trần hành lang, vẫn ghi khoảng cách', () => {
  expect(show(8, 'danger')).toContain('Cách hành lang cất hạ cánh')
  expect(show(0, 'warning')).toContain('Cách hành lang cất hạ cánh')
})

test('dòng "đã ở trong" mang màu của mức cảnh báo, không mang màu nút bấm', () => {
  show(0, 'danger')
  expect(document.querySelector('[data-testid="vị trí"]')!.className).toContain('text-danger-ink')
})

test('danh sách mục tiêu ghi "Trong vùng" thay cho "0 m"', () => {
  const inside = { ...state, current: { ...state.current, distance_m: 0, level: 'danger' as const } }
  const { container } = render(<TargetList states={[inside]} />)
  expect(container.textContent).toContain('Trong vùng')
  expect(container.textContent).not.toContain('0 m')
})
