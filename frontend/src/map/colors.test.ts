import { expect, test } from 'vitest'
import { hexToRgb } from './colors'

test('đổi mã màu token sang RGB cho deck.gl', () => {
  expect(hexToRgb('#ff5c72')).toEqual([255, 92, 114])
})

test('token thiếu hoặc sai định dạng thì báo lỗi, không tự chọn màu khác', () => {
  expect(() => hexToRgb('')).toThrow()
  expect(() => hexToRgb('red')).toThrow()
})

// bản build rút #ffffff thành #fff; không đọc được thì cả trang trắng
test('nhận cả dạng rút gọn #rgb do bước nén CSS sinh ra', () => {
  expect(hexToRgb('#fff')).toEqual([255, 255, 255])
  expect(hexToRgb('#1a2')).toEqual([17, 170, 34])
})
