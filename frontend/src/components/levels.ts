import { Circle, Diamond, Triangle } from 'lucide-react'
import type { Level } from '../data/schema'

// Mỗi mức khác nhau ở cả chữ, hình và màu (không chỉ dựa vào màu)
export const LEVEL_INFO: Record<
  Level,
  { label: string; Icon: typeof Circle; symbol: string; hollow: string; colors: string }
> = {
  // hollow: hình rỗng cho mục tiêu mất dấu trên bản đồ
  watch: { label: 'Theo dõi', Icon: Circle, symbol: '●', hollow: '○', colors: 'bg-watch-soft text-watch-ink' },
  warning: {
    label: 'Cảnh báo',
    Icon: Diamond,
    symbol: '◆',
    hollow: '◇',
    colors: 'bg-warning-soft text-warning-ink',
  },
  danger: {
    label: 'Khẩn',
    Icon: Triangle,
    symbol: '▲',
    hollow: '△',
    colors: 'bg-danger-soft text-danger-ink',
  },
}
