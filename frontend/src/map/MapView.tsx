import { MapboxOverlay, type MapboxOverlayProps } from '@deck.gl/mapbox'
import { setWorkerUrl } from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'
import 'maplibre-gl/dist/maplibre-gl.css'
import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AttributionControl,
  Map as MapGL,
  Marker,
  useControl,
  type MapInstance,
} from 'react-map-gl/maplibre'
import { LEVEL_INFO } from '../components/levels'
import { BUTTON } from '../features/format'
import { AIRPORT_WARM_UP_MS, MAP_MAX_PITCH_DEG, MAP_TILT_DEG } from '../config'
import type { Airport } from './airport'
import { useAirportCamera } from './useAirportCamera'
import { useTiltedBasemap } from './useTiltedBasemap'
import { sceneLighting } from './lighting'
import type { Run } from '../data/schema'
import type { TrackState } from '../data/select'
import { useRunStore } from '../data/store'
import { useTrackStates } from '../features/useTrackStates'
import { basemapStyle, preloadBasemaps } from './basemap'
import { tokenHex } from './colors'
import { buildLayers } from './layers'
import { useTheme } from '../theme'
import { lonLatBounds, toLonLat } from './view'

// Ranh giới sân bay lấy từ OpenStreetMap (ODbL), nên mất nền vẫn phải ghi nguồn
const OSM_CREDIT = '© OpenStreetMap contributors'
const AIRPORT_NOTE = 'Sân bay 3D, tháp trạm 5G (phóng to) và đường tín hiệu: minh họa (© OpenStreetMap)'
const TOGGLE = `${BUTTON} aria-pressed:border-accent aria-pressed:bg-accent aria-pressed:text-on-accent bg-surface`

// MapLibre 6 không tự tìm được worker khi đóng gói bằng Vite
setWorkerUrl(workerUrl)

// Chừa chỗ cho các bảng nổi; co theo cửa sổ để khung nhỏ không bị âm
function panelPadding() {
  const k = Math.min(1, window.innerWidth / 1440, window.innerHeight / 900)
  return { top: 240 * k, bottom: 200 * k, left: 440 * k, right: 380 * k }
}

function DeckOverlay(props: MapboxOverlayProps) {
  const overlay = useControl(() => new MapboxOverlay(props))
  overlay.setProps(props)
  return null
}

export function MapView({ run }: { run: Run }) {
  const selectedId = useRunStore((s) => s.selectedId)
  const select = useRunStore((s) => s.select)
  const presenting = useRunStore((s) => s.presenting)
  const setPresenting = useRunStore((s) => s.setPresenting)
  const [offline, setOffline] = useState(false)
  const styled = useRef(false)
  const [map, setMap] = useState<MapInstance | null>(null)
  const [zoom, setZoom] = useState<number | null>(null)
  const [tilted, setTilted] = useState(false) // theo góc thật của bản đồ, kể cả khi kéo chuột
  const states = useTrackStates(run)
  const theme = useTheme((s) => s.theme)
  const [showCorridor, setShowCorridor] = useState(false)
  const hasCorridor = run.meta.zones.some((z) => z.kind === 'corridor')
  // bay vào vùng có UAV và trạm, không tính vùng cấm rộng cả sân bay
  const camera = useAirportCamera(
    map,
    lonLatBounds({ ...run, meta: { ...run.meta, zones: [] } }),
    panelPadding,
  )
  const [airport, setAirport] = useState<Airport | null>(null)
  useTiltedBasemap(map, tilted)
  // tải sân bay ngay khi bản đồ sẵn sàng, để lúc bấm 3D mô hình đã có
  useEffect(() => {
    if (map)
      void import('./tsn-airport.json').then((m) => setAirport(m.default as unknown as Airport))
  }, [map])
  const [warmUp, setWarmUp] = useState(true)
  useEffect(() => {
    if (!airport) return
    const timer = window.setTimeout(() => setWarmUp(false), AIRPORT_WARM_UP_MS)
    return () => window.clearTimeout(timer)
  }, [airport])
  // về góc phẳng thì trả lại đủ các bảng
  useEffect(() => {
    if (!tilted) setPresenting(false)
  }, [tilted, setPresenting])
  useEffect(() => void preloadBasemaps(), [])
  // chỉ chọn lại khi đổi giao diện: tải trước xong không làm bản đồ đang hiện bị thay
  const basemap = useMemo(() => basemapStyle(theme), [theme])
  // đọc lại mỗi lần vẽ; đổi giao diện thì mã màu đổi nên hai useMemo dưới tự tính lại
  const [canvas, line, surface] = ['canvas', 'line', 'surface'].map(tokenHex)
  const offlineStyle = useMemo(
    () => ({
      version: 8 as const,
      sources: {},
      layers: [
        { id: 'canvas', type: 'background' as const, paint: { 'background-color': canvas } },
      ],
    }),
    [canvas],
  )
  // chân trời khi nghiêng nhiều; truyền bằng prop để react-map-gl gắn lại sau mỗi lần đổi style
  const sky = useMemo(
    () => ({
      'sky-color': canvas,
      'horizon-color': line,
      'fog-color': surface,
      'sky-horizon-blend': 0.9,
      'horizon-fog-blend': 0.8,
      'fog-ground-blend': 0.4,
    }),
    [canvas, line, surface],
  )

  const lonLat = toLonLat(run.meta.origin)
  return (
    <>
      <MapGL
        maxPitch={MAP_MAX_PITCH_DEG}
        onLoad={(e) => {
          setMap(e.target)
          setZoom(e.target.getZoom())
        }}
        onZoom={(e) => setZoom(e.viewState.zoom)}
        onPitch={(e) => setTilted(e.viewState.pitch > 0)}
        initialViewState={{
          bounds: lonLatBounds(run),
          fitBoundsOptions: { padding: panelPadding(), maxZoom: 17 },
        }}
        mapStyle={offline ? offlineStyle : basemap}
        sky={sky}
        attributionControl={false}
        onStyleData={() => (styled.current = true)}
        onError={({ error }) => {
          console.warn(error)
          // chỉ đổi nền khi không tải được style; lỗi lẻ của vài ô bản đồ thì bỏ qua
          if (!styled.current) setOffline(true)
        }}
      >
        {/* góc dưới trái để không nằm dưới thanh phát */}
        <AttributionControl
          key={`${offline}-${tilted}`} // chỉ đọc prop lúc tạo
          position="bottom-left"
          compact={false}
          customAttribution={
            [offline && OSM_CREDIT, tilted && AIRPORT_NOTE].filter(Boolean).join(' · ') || undefined
          }
        />
        <DeckOverlay
          effects={[sceneLighting[theme]]}
          layers={buildLayers(
            run,
            states,
            selectedId,
            select,
            zoom,
            ({ position }) =>
              map?.easeTo({
                center: lonLat(position[0], position[1]),
                zoom: (zoom ?? 12) + 1.5,
              }),
            tilted,
            airport,
            showCorridor,
            warmUp,
            theme,
          )}
          getTooltip={({ object }) => {
            const state = object as Partial<TrackState> | null | undefined
            return state?.current
              ? `${state.id} · ${LEVEL_INFO[state.current.level].label}`
              : null
          }}
        />
        {/* vòng nhấp nháy là phần tử HTML trên mặt đất, khi nghiêng sẽ lệch khỏi UAV trên cao */}
        {states
          .filter((s) => !tilted && s.current.level === 'danger' && !s.lost)
          .map((s) => {
            const [longitude, latitude] = lonLat(s.position[0], s.position[1])
            return (
              <Marker
                key={s.id}
                longitude={longitude}
                latitude={latitude}
                style={{ pointerEvents: 'none' }}
              >
                <span
                  aria-hidden="true"
                  className="block size-11 animate-ping rounded-full border-2 border-danger motion-reduce:hidden"
                />
              </Marker>
            )
          })}
      </MapGL>
      {/* một hàng nút; nút 3D đứng yên ở mép phải khi nút xoay hiện ra */}
      <div className="absolute top-28 right-8 z-10 flex gap-2">
        {tilted && (
          <button
            type="button"
            aria-pressed={camera.orbiting}
            onClick={camera.toggleOrbit}
            className={TOGGLE}
          >
            Xoay quanh sân bay
          </button>
        )}
        <button
          type="button"
          aria-pressed={tilted}
          disabled={!map}
          onClick={() => (tilted ? camera.leave() : camera.enter(MAP_TILT_DEG))}
          className={TOGGLE}
        >
          Góc nhìn 3D
        </button>
      </div>
      {/* hàng dưới: hàng trên đã sát thẻ cảnh báo */}
      <div className="absolute top-40 right-8 z-10 flex gap-2">
        {tilted && (
          <button
            type="button"
            aria-pressed={presenting}
            onClick={() => {
              camera.present(!presenting)
              setPresenting(!presenting)
            }}
            className={TOGGLE}
          >
            Trình diễn
          </button>
        )}
        {hasCorridor && (
          <button
            type="button"
            aria-pressed={showCorridor}
            onClick={() => setShowCorridor((on) => !on)}
            className={TOGGLE}
          >
            Hành lang
          </button>
        )}
      </div>
      {/* chú giải: màu vùng trùng màu mức cảnh báo nên phải nói rõ đây là vùng */}
      <p
        data-testid="chú giải"
        className="absolute top-52 right-8 z-10 flex gap-3 rounded-card border border-line bg-surface px-3 py-0.5 text-xs text-muted"
      >
        {/* vùng không có kind là vùng một lớp: vào vùng là Khẩn nên tô đỏ */}
        {run.meta.zones.some((z) => !z.kind) && (
          <span>
            <span aria-hidden="true" className="text-danger">
              ■
            </span>{' '}
            Vùng cấm
          </span>
        )}
        {run.meta.zones.some((z) => z.kind === 'no_fly') && (
          <span>
            <span aria-hidden="true" className="text-warning">
              ■
            </span>{' '}
            Vùng cấm
          </span>
        )}
        {hasCorridor && (
          <span>
            <span aria-hidden="true" className="text-danger">
              ■
            </span>{' '}
            Hành lang cất hạ cánh
          </span>
        )}
      </p>
      {offline && (
        <p
          role="status"
          className="absolute top-[4.75rem] right-8 z-10 rounded-card border border-line bg-surface px-4 py-1.5 text-sm text-muted"
        >
          Không tải được bản đồ nền. Đang hiển thị nền trống.
        </p>
      )}
    </>
  )
}
