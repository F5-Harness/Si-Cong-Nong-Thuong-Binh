import { create } from 'zustand'

export type Theme = 'light' | 'dark'

// index.html đã gắn data-theme trước khi vẽ; ở đây chỉ đọc lại
const current = (): Theme => (document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light')
export const useTheme = create<{ theme: Theme }>()(() => ({ theme: current() }))

export function toggleTheme() {
  const theme = current() === 'dark' ? 'light' : 'dark'
  document.documentElement.dataset.theme = theme // gắn trước, để tokenRgb đọc ra màu mới
  useTheme.setState({ theme })
  // ?theme= thắng lựa chọn đã lưu, nên bỏ đi để tải lại trang giữ lựa chọn vừa bấm
  const url = new URL(window.location.href)
  if (url.searchParams.has('theme')) {
    url.searchParams.delete('theme')
    window.history.replaceState(null, '', url)
  }
  try {
    localStorage.setItem('theme', theme)
  } catch (error) {
    // trình duyệt chặn bộ nhớ: giao diện vẫn phải đổi, chỉ không nhớ được
    console.warn('Không lưu được lựa chọn giao diện', error)
  }
}
