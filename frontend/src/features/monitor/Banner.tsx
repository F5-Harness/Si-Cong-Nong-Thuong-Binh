import { LEVEL_INFO } from '../../components/levels'
import type { TrackState } from '../../data/select'
import { useRunStore } from '../../data/store'
import { meters } from '../format'
import { byRisk, isInside, markOf, needsAck, zoneLabel } from './model'

// biển đặc màu mức như biển báo sân bay; không có cảnh báo thì là thẻ trung tính
const SIGN = {
  danger: 'border-danger bg-danger text-on-danger',
  warning: 'border-warning bg-warning text-on-warning',
  watch: 'border-line bg-surface text-ink',
}

export function Banner({ states }: { states: TrackState[] }) {
  const marks = useRunStore((s) => s.marks)
  const live = states.filter((s) => !s.lost)
  const level = (['danger', 'warning'] as const).find((l) =>
    live.some((s) => s.current.level === l),
  )
  const group = live.filter((s) => s.current.level === level).sort(byRisk)
  const first =
    group.find((s) => needsAck(s, marks)) ?? group.find((s) => markOf(s, marks) !== 'false')
  // mục tiêu đang cảnh báo mà mất dấu thì không được biến khỏi banner
  const lost = states.filter((s) => s.lost && s.current.level !== 'watch')
  const tone = level ?? (lost.length > 0 ? 'danger' : 'watch')

  const title = level
    ? `${group.length} UAV ${LEVEL_INFO[level].label.toLowerCase()}`
    : lost.length > 0
      ? 'Mất dấu mục tiêu đang cảnh báo'
      : 'Không có cảnh báo'

  const where =
    first &&
    (isInside(first.current)
      ? `đã vào ${zoneLabel(first.current)}`
      : `cách ${zoneLabel(first.current)} ${meters(first.current.distance_m)}`)

  return (
    <section
      role="status"
      className={`pointer-events-auto animate-rise border px-4 py-3 shadow-card motion-reduce:animate-none xl:px-5 xl:py-4 ${SIGN[tone]}`}
    >
      <p className="text-2xl font-extrabold xl:text-3xl uppercase">
        <span className={tone === 'watch' ? '' : 'animate-pulse motion-reduce:animate-none'}>
          {LEVEL_INFO[tone].symbol}
        </span>{' '}
        {title}
      </p>
      <p className="mt-1 text-sm font-bold">
        {first
          ? `Ưu tiên: ${first.id} ${where}${group.length > 1 ? ` · còn ${group.length - 1} mục tiêu khác` : ''}`
          : group.length > 0
            ? 'Các mục tiêu này đã được đánh dấu báo giả'
            : `Đang theo dõi ${live.length} mục tiêu`}
      </p>
      {lost.map((s) => (
        <p key={s.id} className="mt-1 text-sm font-bold">
          {s.id} mất dấu khi đang {LEVEL_INFO[s.current.level].label}
        </p>
      ))}
    </section>
  )
}
