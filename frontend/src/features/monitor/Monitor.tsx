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
    <>
      {!presenting && (
        <div className="pointer-events-none absolute top-24 bottom-8 left-8 flex w-96 flex-col justify-between gap-4">
          <TargetList states={states} />
          <Events states={states} />
        </div>
      )}
      {/* màn rộng thì giữ thẻ gọn ở giữa để còn thấy bản đồ */}
      <div className="pointer-events-none absolute top-24 right-[25rem] bottom-8 left-[27rem] flex flex-col items-center justify-between gap-4 *:w-full *:max-w-2xl">
        <Banner states={states} />
        {target && !presenting && <Actions target={target} states={states} />}
      </div>
      <div className="pointer-events-none absolute top-24 right-8 bottom-8 flex w-88 flex-col justify-between gap-4">
        <div className="mt-[clamp(0px,16vh,9rem)] flex min-h-0 flex-col">
          <Detail target={target} cpi_s={run.meta.cpi_s} />
        </div>
        <div className="flex flex-col gap-3">
          <Legend run={run} />
          <TimeBar duration_s={run.meta.duration_s} step_s={run.meta.cpi_s} />
        </div>
      </div>
    </>
  )
}
