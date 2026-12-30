import { useEffect } from 'react'
import type { Run } from '../../data/schema'
import { useRunStore } from '../../data/store'
import { TimeBar } from '../playback/TimeBar'
import { TargetList } from '../targets/TargetList'
import { useTrackStates } from '../useTrackStates'
import { Actions } from './Actions'
import { Banner } from './Banner'
import { Detail } from './Detail'
import { Events } from './Events'
import { Legend } from './Legend'
import { nextTarget } from './model'

export function Monitor({ run }: { run: Run }) {
  const states = useTrackStates(run)
  const selectedId = useRunStore((s) => s.selectedId)
  const select = useRunStore((s) => s.select)
  const marks = useRunStore((s) => s.marks)
  const presenting = useRunStore((s) => s.presenting)
  const target = states.find((s) => s.id === selectedId)
  const urgent = nextTarget(
    states.filter((s) => !s.lost),
    marks,
    null,
  )?.id

  // chỉ tự chọn khi chưa chọn gì; không giành mục tiêu người dùng đang xem
  useEffect(() => {
    if (!selectedId && urgent) select(urgent)
  }, [selectedId, urgent, select])

  return (
    // dưới xl: ba cột tan vào một danh sách cuộn, thứ tự thẻ do `order-*` của từng thẻ
    <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-3 overflow-y-auto px-3 pb-3 xl:contents">
      {!presenting && (
        <div className="pointer-events-none contents w-96 flex-col justify-between gap-4 xl:absolute xl:top-24 xl:bottom-8 xl:left-8 xl:flex">
          <TargetList states={states} />
          <Events states={states} />
        </div>
      )}
      {/* màn rộng thì giữ thẻ gọn ở giữa để còn thấy bản đồ */}
      <div className="pointer-events-none contents flex-col justify-between gap-4 xl:absolute xl:top-24 xl:right-[25rem] xl:bottom-8 xl:left-[27rem] xl:flex xl:items-center xl:*:w-full xl:*:max-w-2xl">
        {/* nền đặc: khi cuộn, các thẻ khác không lộ ra quanh banner */}
        <div className="sticky top-0 z-10 order-1 -mx-3 -mb-2 shrink-0 overflow-hidden bg-canvas p-3 pb-2 xl:contents xl:*:w-full xl:*:max-w-2xl">
          <Banner states={states} />
        </div>
        {target && !presenting && <Actions target={target} states={states} />}
      </div>
      <div className="pointer-events-none contents w-88 flex-col xl:absolute xl:top-24 xl:right-8 xl:bottom-8 xl:flex justify-between gap-4">
        <div className="contents min-h-0 xl:mt-[clamp(0px,16vh,9rem)] xl:flex flex-col">
          <Detail target={target} cpi_s={run.meta.cpi_s} />
        </div>
        <div className="contents xl:flex xl:flex-col xl:gap-3">
          <Legend run={run} />
          <TimeBar duration_s={run.meta.duration_s} step_s={run.meta.cpi_s} />
        </div>
      </div>
    </div>
  )
}
