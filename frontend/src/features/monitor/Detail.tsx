import { formatClock, type TrackState } from '../../data/select'
import { CARD, LIFT, meters } from '../format'
import { heading, isInside, secondsInZone, zoneLabel } from './model'

const LEVEL_TEXT = { watch: 'text-watch-ink', warning: 'text-warning-ink', danger: 'text-danger-ink' }

export function Detail({ target, cpi_s }: { target: TrackState | undefined; cpi_s: number }) {
  if (!target) {
    return (
      <section className={`${CARD} order-4 shrink-0 p-5 text-sm xl:order-none text-muted`}>
        Chọn một mục tiêu trên bản đồ hoặc trong danh sách.
      </section>
    )
  }
  const { id, current, lost, seen_s } = target
  const inZone_s = secondsInZone(target, cpi_s)
  const rows = [
    ['Hướng bay', heading(current.vx_mps, current.vy_mps)],
    ['Độ cao', meters(current.z_m)],
    ['Tốc độ', `${Math.hypot(current.vx_mps, current.vy_mps).toFixed(1)} m/s`],
    // đã ở trong thì thời gian là số lớn phía trên, không lặp lại ở đây
    ...(inZone_s === null
      ? [[current.zone_kind === 'corridor' ? 'Trong hành lang' : 'Trong vùng', 'Chưa vào']]
      : []),
  ]
  return (
    <section aria-labelledby="detail" className={`${CARD} ${LIFT} order-4 shrink-0 p-5 xl:order-none xl:min-h-0 xl:shrink xl:overflow-auto`}>
      <h2 id="detail" className="mb-2 font-bold">
        {id} đang chọn
      </h2>
      {lost && (
        <p className="mb-2 text-sm font-bold text-warning-ink">
          Mất dấu từ {formatClock(seen_s)}. Số liệu là lần cuối còn thấy.
        </p>
      )}
      {isInside(current) ? (
        <>
          <p data-testid="vị trí" className={`text-lg font-bold ${LEVEL_TEXT[current.level]}`}>
            Đã ở trong {zoneLabel(current)}
          </p>
          <p className="font-mono text-5xl font-bold">{(inZone_s ?? 0).toFixed(1)} s</p>
        </>
      ) : (
        <>
          <p className="text-sm">Cách {zoneLabel(current)}</p>
          <p className="font-mono text-5xl font-bold">{meters(current.distance_m)}</p>
        </>
      )}
      <dl>
        {rows.map(([name, value]) => (
          <div key={name} className="flex justify-between border-b border-line py-2.5 text-sm">
            <dt>{name}</dt>
            <dd className="font-mono font-bold">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}
