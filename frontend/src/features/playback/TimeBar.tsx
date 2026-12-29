import { Pause, Play } from 'lucide-react'
import { useEffect } from 'react'
import { formatClock } from '../../data/select'
import { SPEEDS, useRunStore } from '../../data/store'
import { CARD, PRIMARY } from '../format'

export function TimeBar({ duration_s, step_s }: { duration_s: number; step_s: number }) {
  const { t_s, playing, speed, togglePlay, setSpeed, seek, advance } = useRunStore()

  useEffect(() => {
    if (!playing) return
    let previous = performance.now()
    const timer = setInterval(() => {
      const now = performance.now()
      advance((now - previous) / 1000)
      previous = now
    }, 100)
    return () => clearInterval(timer)
  }, [playing, advance])

  return (
    <section aria-label="Phát lại" className={`${CARD} order-3 shrink-0 p-4 xl:order-none`}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <button
          type="button"
          aria-label={playing ? 'Tạm dừng' : 'Phát'}
          onClick={togglePlay}
          className={`${PRIMARY} w-11 !px-0`}
        >
          {playing ? <Pause className="mx-auto" size={18} /> : <Play className="mx-auto" size={18} />}
        </button>
        <span className="font-mono text-sm whitespace-nowrap">
          {formatClock(t_s)} / {formatClock(duration_s)}
        </span>
        <div className="ml-auto flex gap-1">
          {SPEEDS.map((value) => (
            <button
              key={value}
              type="button"
              aria-pressed={speed === value}
              onClick={() => setSpeed(value)}
              className="cursor-pointer rounded-full border border-line px-2.5 py-1 text-xs max-xl:min-h-11 max-xl:min-w-11 aria-pressed:border-accent aria-pressed:text-accent"
            >
              {value}×
            </button>
          ))}
        </div>
      </div>
      <input
        type="range"
        aria-label="Thời điểm xem"
        min={0}
        max={duration_s}
        step={step_s}
        value={t_s}
        onChange={(e) => seek(Number(e.target.value))}
        className="mt-3 w-full accent-accent max-xl:mt-1 max-xl:h-11"
      />
      <p className="mt-1 text-xs text-muted">Phát lại bản ghi, không phải trực tiếp</p>
    </section>
  )
}
