import { LEVEL_INFO } from '../../components/levels'
import type { Level, Run } from '../../data/schema'
import { CARD } from '../format'

const MARK_COLOR: Record<Level, string> = { watch: 'text-watch', warning: 'text-warning', danger: 'text-danger' }

function Item({ mark, color, children }: { mark: string; color: string; children: string }) {
  return (
    <span className="whitespace-nowrap">
      <span aria-hidden="true" className={color}>
        {mark}
      </span>{' '}
      {children}
    </span>
  )
}

// Chú giải bản đồ: màu vùng trùng màu mức cảnh báo nên phải nói rõ đâu là vùng, đâu là UAV
export function Legend({ run }: { run: Run }) {
  const { zones } = run.meta
  return (
    <section data-testid="chú giải" aria-label="Chú giải bản đồ" className={`${CARD} order-7 shrink-0 px-4 py-2 text-xs text-muted xl:order-none`}>
      <p className="flex flex-wrap gap-x-3">
        {/* vùng không có kind là vùng một lớp: vào vùng là Khẩn nên tô đỏ */}
        {zones.some((z) => !z.kind) && (
          <Item mark="■" color="text-danger">
            Vùng cấm
          </Item>
        )}
        {zones.some((z) => z.kind === 'no_fly') && (
          <Item mark="■" color="text-warning">
            Vùng cấm
          </Item>
        )}
        {zones.some((z) => z.kind === 'corridor') && (
          <Item mark="■" color="text-danger">
            Hành lang cất hạ cánh
          </Item>
        )}
        <span className="whitespace-nowrap">Vòng: khoảng cách tới Trạm 5G</span>
      </p>
      <p className="flex flex-wrap gap-x-3">
        {(Object.keys(LEVEL_INFO) as Level[]).map((level) => (
          <Item key={level} mark={LEVEL_INFO[level].symbol} color={MARK_COLOR[level]}>
            {LEVEL_INFO[level].label}
          </Item>
        ))}
        <Item mark="○" color="text-muted">
          Mất dấu
        </Item>
      </p>
    </section>
  )
}
