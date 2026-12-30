// OpenFreeMap: không cần key; có nền thì MapLibre tự hiện ghi nguồn từ style
import type { StyleSpecification } from 'maplibre-gl'
import type { Theme } from '../theme'

export const BASEMAP_URL: Record<Theme, string> = {
  light: 'https://tiles.openfreemap.org/styles/positron',
  dark: 'https://tiles.openfreemap.org/styles/dark',
}

const loaded: Partial<Record<Theme, StyleSpecification>> = {}

// Tải sẵn hai kiểu nền: đổi giao diện thì bản đồ đổi cùng lúc với bảng, kể cả khi lúc đó mất mạng
export const preloadBasemaps = () =>
  Promise.all(
    (Object.keys(BASEMAP_URL) as Theme[]).map(async (theme) => {
      if (loaded[theme]) return
      try {
        const response = await fetch(BASEMAP_URL[theme])
        if (!response.ok) throw new Error(`HTTP ${response.status}`)
        loaded[theme] = { ...(await response.json()), transition: { duration: 0 } }
      } catch (error) {
        // chưa tải trước được thì lúc đổi MapLibre tự tải theo địa chỉ và tự báo lỗi
        console.warn(`Không tải trước được bản đồ nền ${theme}`, error)
      }
    }),
  )

// MapLibre sửa trên đối tượng đang dùng nên mỗi lần đưa một bản riêng
export const basemapStyle = (theme: Theme) =>
  loaded[theme] ? structuredClone(loaded[theme]) : BASEMAP_URL[theme]
