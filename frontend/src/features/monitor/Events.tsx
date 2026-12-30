import { AlertBadge } from '../../components/AlertBadge'
import { formatClock, type TrackState } from '../../data/select'
import { useRunStore } from '../../data/store'
import { CARD, LIFT } from '../format'
import { levelEvents } from './model'

export function Events({ states }: { states: TrackState[] }) {
  const select = useRunStore((s) => s.select)
  const marks = useRunStore((s) => s.marks)
  const t_s = useRunStore((s) => s.t_s)
  return (
    <section aria-labelledby="events" className={`${CARD} ${LIFT} order-6 flex h-52 xl:order-none xl:h-36 shrink-0 flex-col p-4`}>
      <h2 id="events" className="mb-1 font-bold">
        Diễn biến
      </h2>
      <ul className="min-h-0 flex-1 overflow-auto text-sm">
        {levelEvents(states, marks, t_s).map((e) => (
          <li key={`${e.id}-${e.t_s}-${e.text}`} className="border-b border-line">
            <button
              type="button"
              onClick={() => select(e.id)}
              className="flex w-full cursor-pointer items-center justify-between gap-3 py-1 text-left max-xl:min-h-11"
            >
              <span>
                <span className="font-mono">{formatClock(e.t_s)}</span> {e.id} {e.text}
              </span>
              <AlertBadge level={e.level} />
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
