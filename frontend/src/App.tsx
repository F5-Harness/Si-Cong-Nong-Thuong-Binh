import { Moon, Sun } from 'lucide-react'
import { useEffect, useState } from 'react'
import { loadFromQuery, runFolder } from './data/source'
import { useRunStore } from './data/store'
import { Monitor } from './features/monitor/Monitor'
import { Signal } from './features/signal/Signal'
import { MapView } from './map/MapView'
import { toggleTheme, useTheme } from './theme'

const TAB =
  'min-h-11 cursor-pointer rounded-card px-4 text-sm whitespace-nowrap xl:px-5 font-bold aria-[current=page]:bg-accent aria-[current=page]:text-on-accent disabled:cursor-default disabled:opacity-40'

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
    <div className="relative h-dvh overflow-hidden">
      {run && screen === 'signal' && <Signal folder={runFolder(window.location.search)} />}
      {run && screen === 'monitor' && (
        // dưới xl: bản đồ và các thẻ chia nhau màn hình (dọc: trên/dưới, ngang: trái/phải)
        <main className="absolute inset-x-0 top-26 bottom-0 flex flex-col min-[820px]:top-18 xl:inset-0 xl:block landscape:max-xl:flex-row">
          {/* isolate: lớp vẽ của bản đồ không được đè lên các thẻ */}
          <div className="relative isolate h-[42%] shrink-0 xl:absolute xl:inset-0 xl:h-auto landscape:max-xl:h-full landscape:max-xl:w-1/2">
            <MapView run={run} />
          </div>
          <Monitor run={run} />
        </main>
      )}

      <header className="pointer-events-none absolute inset-x-0 top-0 h-26 bg-canvas min-[820px]:h-18 xl:h-24 xl:bg-transparent">
        <h1 className="absolute top-2.5 left-3 text-base font-extrabold max-[359px]:sr-only min-[390px]:text-lg min-[820px]:top-5 xl:top-8 xl:left-8 xl:text-2xl">AirGuard 5G</h1>
        <nav
          aria-label="Màn hình"
          className="pointer-events-auto absolute top-11 left-1/2 flex min-[820px]:top-1.5 xl:top-5 -translate-x-1/2 gap-1.5 rounded-card border border-line bg-surface p-1.5 shadow-card"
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
        {/* dưới xl phần đầu trang đã có nền đặc, nên khung nền chỉ dùng ở màn rộng */}
        <div className="absolute top-2 right-3 flex max-w-60 flex-wrap justify-end gap-x-3 text-[11px] min-[820px]:top-4 xl:top-6 xl:right-8 xl:max-w-[22rem] xl:gap-y-1 xl:rounded-2xl xl:bg-surface/90 xl:px-3 xl:py-1.5 xl:text-xs text-muted">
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
          className="mx-3 mt-28 max-w-2xl xl:mx-8 xl:mt-24 rounded-card border border-danger bg-danger-soft p-5 whitespace-pre-wrap text-danger-ink"
        >
          {error}
        </div>
      )}
    </div>
  )
}
