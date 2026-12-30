/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { describe, expect, test } from 'vitest'

// Đọc thẳng file: Vitest trả chuỗi rỗng khi import CSS
const css = readFileSync(new URL('./index.css', import.meta.url), 'utf8')

const read = (block: string) =>
  Object.fromEntries(
    [...block.matchAll(/--color-([\w-]+):\s*(#[0-9a-f]{6});/gi)].map((m) => [m[1], m[2]]),
  )
const [darkCss, lightCss] = css.split(":root[data-theme='light']")
const themes = { tối: read(darkCss), sáng: read(lightCss) }

test('nền sáng khai báo đủ mọi token màu của nền tối', () => {
  expect(Object.keys(themes.sáng).sort()).toEqual(Object.keys(themes.tối).sort())
})

// Độ sáng tương đối và tỉ lệ tương phản theo WCAG 2.x
function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

// [chữ, nền] của mọi cặp màu dùng cho chữ
const TEXT = [
  ['ink', 'canvas'],
  ['ink', 'surface'],
  ['muted', 'canvas'],
  ['muted', 'surface'],
  ['on-accent', 'accent'],
  ['danger-ink', 'danger-soft'],
  ['warning-ink', 'warning-soft'],
  ['watch-ink', 'watch-soft'],
  ['danger-ink', 'surface'],
  ['warning-ink', 'surface'],
  ['watch-ink', 'surface'],
  ['on-danger', 'danger'],
  ['on-warning', 'warning'],
  ['on-watch', 'watch'],
  ['accent', 'surface'],
  ['ink', 'danger-soft'],
  ['ink', 'warning-soft'],
  ['ink', 'watch-soft'],
]
// dấu, đường, khung trên bản đồ: WCAG 1.4.11 đòi 3:1. Vàng của nền sáng không đạt (khoảng 2,7:1),
// nên dấu trên bản đồ sáng viền bằng ink (map/layers.ts) và cặp được kiểm là ink
const SHAPES = ['danger', 'watch', 'accent', 'ink'].flatMap((c) => [
  [c, 'canvas'],
  [c, 'surface'],
])

describe.each(Object.entries(themes))('nền %s', (_, tokens) => {
  test.each(TEXT)('chữ %s trên %s ≥ 4.5:1', (fg, bg) => {
    expect(contrast(tokens[fg], tokens[bg])).toBeGreaterThanOrEqual(4.5)
  })
  test.each(SHAPES)('hình %s trên %s ≥ 3:1', (fg, bg) => {
    expect(contrast(tokens[fg], tokens[bg])).toBeGreaterThanOrEqual(3)
  })
})

test('nền tối: vàng của mức Cảnh báo đạt 3:1 không cần viền', () => {
  expect(contrast(themes.tối.warning, themes.tối.canvas)).toBeGreaterThanOrEqual(3)
})
