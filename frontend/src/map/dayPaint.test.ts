/// <reference types="node" />
import { readdirSync, readFileSync } from 'node:fs'
import { expect, test } from 'vitest'
import { DAY_PAINT } from './dayPaint'

test('bảng ban ngày cùng tên, cùng thứ tự với palette() của script dựng mô hình', () => {
  const script = readFileSync(new URL('../../scripts/build_airport.py', import.meta.url), 'utf8')
  const body = script.slice(script.indexOf('def palette'), script.indexOf('def reset'))
  expect(Object.keys(DAY_PAINT)).toEqual([...body.matchAll(/^\s+"(\w+)": \(/gm)].map((m) => m[1]))
})

const dir = new URL('../../public/airport/', import.meta.url)
test.each(readdirSync(dir).filter((f) => f.endsWith('.glb')))('%s dùng bảng màu đủ số ô', (file) => {
  const glb = readFileSync(new URL(file, dir))
  const jsonBytes = glb.readUInt32LE(12) // sau 12 byte tiêu đề là độ dài khối JSON
  const json = JSON.parse(glb.toString('utf8', 20, 20 + jsonBytes))
  expect(json.materials.map((m: { name: string }) => m.name)).toEqual(['swatches'])
  for (const image of json.images) {
    const png = 28 + jsonBytes + (json.bufferViews[image.bufferView].byteOffset ?? 0)
    expect(glb.readUInt32BE(png + 16)).toBe(Object.keys(DAY_PAINT).length) // bề rộng ảnh PNG
  }
})
