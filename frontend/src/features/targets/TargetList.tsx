import { useEffect, useRef, useState } from 'react'
import { AlertBadge } from '../../components/AlertBadge'
import { LEVEL_INFO } from '../../components/levels'
import type { Level } from '../../data/schema'
import { formatClock, type TrackState } from '../../data/select'
import { useRunStore } from '../../data/store'
import { CARD, meters } from '../format'
import { groupByLevel, isInside, markOf, type Marks } from '../monitor/model'

const STICKY_PX = 64 // hai hàng tiêu đề dính ở đầu danh sách

function status(s: TrackState, marks: Marks) {
  if (s.lost) return `Mất dấu từ ${formatClock(s.seen_s)}`
  const kind = markOf(s, marks)
  if (kind) return kind === 'ack' ? 'Đã xác nhận' : 'Báo giả'
  return s.current.level === 'watch' ? '—' : 'Chưa xác nhận'
}

// vạch màu mức ở mép trái mỗi dải, như giá cài băng tiến trình chuyến bay
const BAR = { danger: 'border-l-danger', warning: 'border-l-warning', watch: 'border-l-watch' }
const INK = { danger: 'text-danger-ink', warning: 'text-warning-ink', watch: 'text-watch-ink' }

export function TargetList({ states }: { states: TrackState[] }) {
  const [filter, setFilter] = useState<Level | 'all'>('all')
  const selectedId = useRunStore((s) => s.selectedId)
  const select = useRunStore((s) => s.select)
  const marks = useRunStore((s) => s.marks)
  const selectedRow = useRef<HTMLTableRowElement>(null)
  const groups = groupByLevel(states)
  const scroller = useRef<HTMLDivElement>(null)
  const seenAlerts = useRef(new Set<string>())
  const [hasNew, setHasNew] = useState(false)

  // cảnh báo mới xuất hiện khi người trực đang cuộn xuống thì báo, không tự kéo danh sách
  useEffect(() => {
    const keys = states
      .filter((s) => s.current.level !== 'watch' && !s.lost)
      .map((s) => `${s.id}:${s.current.level}`)
    const fresh = keys.some((key) => !seenAlerts.current.has(key))
    keys.forEach((key) => seenAlerts.current.add(key))
    if (fresh && (scroller.current?.scrollTop ?? 0) > 0) setHasNew(true)
  }, [states])

  // chọn trên bản đồ thì cuộn danh sách tới hàng đó
  useEffect(() => {
    const box = scroller.current
    const row = selectedRow.current
    if (!box || !row) return
    // không dùng scrollIntoView: trên điện thoại nó kéo luôn cả cột thẻ
    const bottom = row.offsetTop + row.offsetHeight
    if (row.offsetTop - STICKY_PX < box.scrollTop) box.scrollTop = row.offsetTop - STICKY_PX
    else if (bottom > box.scrollTop + box.clientHeight) box.scrollTop = bottom - box.clientHeight
  }, [selectedId])

  const chips = [
    { key: 'all' as const, count: states.length, label: 'Tất cả', colors: '' },
    ...groups.map((g) => ({
      key: g.level,
      count: g.states.length,
      label: `${LEVEL_INFO[g.level].symbol} ${LEVEL_INFO[g.level].label}`,
      // không có mục nào thì để trung tính, màu mức chỉ dành cho mức đang có
      colors: g.states.length > 0 ? LEVEL_INFO[g.level].colors : 'bg-surface text-muted',
    })),
  ]

  return (
    <section aria-labelledby="targets" className={`${CARD} order-5 flex shrink-0 flex-col p-4 xl:order-none xl:min-h-0 xl:shrink`}>
      <h2 id="targets" className="mb-3 font-bold">
        Mục tiêu · xếp theo nguy cơ
      </h2>
      <div className="mb-3 flex gap-1.5">
        {chips.map((chip) => (
          <button
            key={chip.key}
            type="button"
            aria-pressed={filter === chip.key}
            onClick={() => setFilter(chip.key)}
            className={`flex-1 cursor-pointer rounded-sm border border-line px-1 py-1.5 text-[11px] leading-tight aria-pressed:border-accent aria-pressed:ring-1 aria-pressed:ring-accent ${chip.colors}`}
          >
            <b className="block text-lg">{chip.count}</b>
            {chip.label}
          </button>
        ))}
      </div>

      <div className="relative flex min-h-0 flex-1 flex-col">
      <div
        ref={scroller}
        role="region"
        aria-label="Danh sách cuộn"
        tabIndex={0}
        onScroll={(e) => e.currentTarget.scrollTop === 0 && setHasNew(false)}
        className="max-h-80 min-h-0 flex-1 overflow-auto xl:max-h-none"
      >
        <table className="w-full border-separate border-spacing-x-0 border-spacing-y-1 text-left text-xs whitespace-nowrap max-[359px]:text-[10px] landscape:max-[819px]:text-[10px]">
          <thead className="sticky top-0 z-10 bg-surface text-muted">
            <tr className="[&>th]:border-b [&>th]:border-line">
              <th className="px-2 py-1.5">Mã UAV</th>
              <th className="max-xl:whitespace-normal">Mức cảnh báo</th>
              <th className="max-xl:px-1.5">
                Cách vùng/
                <br />
                hành lang
              </th>
              <th className="max-xl:whitespace-normal">Trạng thái</th>
            </tr>
          </thead>
          {groups
            .filter((g) => g.states.length > 0 && (filter === 'all' || filter === g.level))
            .map(({ level, states }) => {
              const { symbol, label } = LEVEL_INFO[level]
              return (
                <tbody key={level}>
                  <tr>
                    <th
                      colSpan={4}
                      scope="rowgroup"
                      className={`sticky top-9 bg-surface px-1 pt-1.5 ${INK[level]}`}
                    >
                      {symbol} {label} · {states.length}
                    </th>
                  </tr>
                  {states.map((s) => (
                    <tr
                      key={s.id}
                      ref={s.id === selectedId ? selectedRow : null}
                      aria-selected={s.id === selectedId}
                      onClick={() => select(s.id)}
                      className={`h-11 cursor-pointer xl:h-10 [&>td]:bg-canvas aria-selected:outline-2 aria-selected:outline-accent aria-selected:[&>td]:bg-accent/15 ${s.lost ? 'text-muted' : ''}`}
                    >
                      <td className={`border-l-[6px] px-2 font-mono font-bold ${s.lost ? 'border-l-line' : BAR[level]}`}>
                        <button type="button" className="cursor-pointer">
                          {s.id}
                        </button>
                      </td>
                      <td>
                        {s.lost ? '—' : <AlertBadge level={level} />}
                      </td>
                      <td className="max-xl:px-1.5">
                        {isInside(s.current) ? 'Trong vùng' : meters(s.current.distance_m)}
                      </td>
                      <td className="pr-1 whitespace-normal">{status(s, marks)}</td>
                    </tr>
                  ))}
                </tbody>
              )
            })}
        </table>
      </div>
      {hasNew && (
        <button
          type="button"
          onClick={() => {
            if (scroller.current) scroller.current.scrollTop = 0
            setHasNew(false)
          }}
          className="absolute bottom-2 left-1/2 min-h-11 -translate-x-1/2 cursor-pointer rounded-full bg-accent px-4 text-xs font-bold whitespace-nowrap text-on-accent shadow-card"
        >
          ▲ Có cảnh báo mới · về đầu
        </button>
      )}
      </div>
    </section>
  )
}
