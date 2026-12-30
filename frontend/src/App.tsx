import { Moon, Sun } from 'lucide-react'
import { useEffect, useState } from 'react'
import { loadFromQuery, runFolder } from './data/source'
import { useRunStore } from './data/store'
import { Monitor } from './features/monitor/Monitor'
import { Signal } from './features/signal/Signal'
import { MapView } from './map/MapView'
import { toggleTheme, useTheme } from './theme'

const TAB =
  'min-h-11 cursor-pointer rounded-card px-5 text-sm font-bold aria-[current=page]:bg-accent aria-[current=page]:text-on-accent disabled:cursor-default disabled:opacity-40'

export default function App() {
  const [screen, setScreen] = useState<'monitor' | 'signal'>('monitor')
  const run = useRunStore((s) => s.run)
  const isFixture = useRunStore((s) => s.isFixture)
  const error = useRunStore((s) => s.error)
  const setRun = useRunStore((s) => s.setRun)
  const theme = useTheme((s) => s.theme)
  const fail = useRunStore((s) => s.fail)

  useEffect(() => {
    loadFromQuery(window.location.search).then(
      ({ run, isFixture }) => setRun(run, isFixture),
      (cause: unknown) => fail(cause instanceof Error ? cause.message : String(cause)),
    )
  }, [setRun, fail])

  return (
    <div className="relative h-screen overflow-hidden">
      {run && screen === 'signal' && <Signal folder={runFolder(window.location.search)} />}
      {run && screen === 'monitor' && (
        <main className="absolute inset-0">
          <MapView run={run} />
          <Monitor run={run} />
        </main>
      )}

      <header className="pointer-events-none absolute inset-x-0 top-0 h-24">
        <h1 className="absolute top-8 left-8 text-2xl font-extrabold">AirGuard 5G</h1>
        <nav
          aria-label="Màn hình"
          className="pointer-events-auto absolute top-5 left-1/2 flex -translate-x-1/2 gap-1.5 rounded-card border border-line bg-surface p-1.5 shadow-card"
        >
          {(
            [
              ['monitor', 'Giám sát'],
              ['signal', 'Tín hiệu'],
            ] as const
          ).map(([key, name]) => (
            <button
              key={key}
              type="button"
              aria-current={screen === key ? 'page' : undefined}
              onClick={() => setScreen(key)}
              className={TAB}
            >
              {name}
            </button>
          ))}
          <button type="button" disabled title="Sắp có" className={TAB}>
            Phát lại
          </button>
          <button
            type="button"
            aria-label={theme === 'dark' ? 'Chuyển sang nền sáng' : 'Chuyển sang nền tối'}
            onClick={toggleTheme}
            className="grid size-11 cursor-pointer place-items-center rounded-card border border-line"
          >
            {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
          </button>
        </nav>
        <div className="absolute top-6 right-8 flex max-w-[22rem] flex-wrap justify-end gap-x-3 gap-y-1 rounded-2xl bg-surface/90 px-3 py-1.5 text-xs text-muted">
          <p className="font-bold text-ink">
            Dữ liệu mô phỏng
          </p>
          {run?.meta.mock && (
            <>
              <p>Dữ liệu mẫu ({isFixture ? 'fixture' : 'mock'})</p>
              <p>Vùng cấm tạm, chưa phải ranh thật</p>
            </>
          )}
        </div>
      </header>

      {!run && !error && <p className="p-8 pt-24 text-muted">Đang tải dữ liệu…</p>}
      {error && (
        <div
          role="alert"
          className="mx-8 mt-24 max-w-2xl rounded-card border border-danger bg-danger-soft p-5 whitespace-pre-wrap text-danger-ink"
        >
          {error}
        </div>
      )}
    </div>
  )
}
