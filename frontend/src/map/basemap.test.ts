import { afterEach, expect, test, vi } from 'vitest'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.resetModules()
})

test('tải sẵn hai kiểu nền để đổi ngay, không gọi mạng và không chuyển màu dần', async () => {
  vi.stubGlobal('fetch', async (url: string) => Response.json({ version: 8, name: url, layers: [] }))
  const { BASEMAP_URL, basemapStyle, preloadBasemaps } = await import('./basemap')
  await preloadBasemaps()
  for (const theme of ['light', 'dark'] as const)
    expect(basemapStyle(theme)).toMatchObject({ name: BASEMAP_URL[theme], transition: { duration: 0 } })
  // bản đồ được sửa trên style đang dùng, nên mỗi lần đưa một bản riêng
  expect(basemapStyle('light')).not.toBe(basemapStyle('light'))
})

test('không tải trước được thì đưa địa chỉ cho MapLibre tự tải, có cảnh báo', async () => {
  vi.stubGlobal('fetch', async () => new Response('', { status: 503 }))
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})
  const { BASEMAP_URL, basemapStyle, preloadBasemaps } = await import('./basemap')
  await preloadBasemaps()
  expect(basemapStyle('dark')).toBe(BASEMAP_URL.dark)
  expect(warn).toHaveBeenCalledTimes(2)
})
