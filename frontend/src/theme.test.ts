// @vitest-environment jsdom
/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { afterEach, expect, test, vi } from 'vitest'
import { toggleTheme, useTheme } from './theme'

afterEach(() => {
  vi.restoreAllMocks()
  delete document.documentElement.dataset.theme
  localStorage.clear()
  window.history.replaceState(null, '', '/')
  useTheme.setState(useTheme.getInitialState())
})

const blocked = () => {
  throw new DOMException('bị chặn', 'SecurityError')
}
// đoạn script trong index.html chạy trước khi trang vẽ
const boot = () => {
  const html = readFileSync(resolve(process.cwd(), 'index.html'), 'utf8')
  new Function(/<script>([\s\S]*?)<\/script>/.exec(html)![1])()
  return document.documentElement.dataset.theme
}

test('lúc tải trang: mặc định sáng, nhớ lựa chọn, ?theme= thắng', () => {
  expect(boot()).toBe('light')
  localStorage.setItem('theme', 'dark')
  expect(boot()).toBe('dark')
  window.history.replaceState(null, '', '/?theme=light')
  expect(boot()).toBe('light')
})

test('trình duyệt chặn bộ nhớ: vẫn gắn data-theme, nút vẫn đổi cả bảng lẫn bản đồ', () => {
  vi.spyOn(console, 'warn').mockImplementation(() => {})
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(blocked)
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(blocked)
  expect(boot()).toBe('light')
  toggleTheme()
  expect(document.documentElement.dataset.theme).toBe('dark')
  expect(useTheme.getState().theme).toBe('dark')
})

test('bấm đổi thì bỏ ?theme= trên địa chỉ, để tải lại trang giữ lựa chọn vừa bấm', () => {
  window.history.replaceState(null, '', '/?run=data/x&theme=light')
  document.documentElement.dataset.theme = 'light'
  toggleTheme()
  expect(window.location.search).toBe('?run=data%2Fx')
  expect(boot()).toBe('dark')
})
