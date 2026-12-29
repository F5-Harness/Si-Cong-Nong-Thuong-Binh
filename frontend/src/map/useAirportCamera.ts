// Camera cảnh 3D: mở toàn cảnh sân bay, bay vào vùng có UAV, và tự xoay khi trình diễn.
// Người dùng chạm vào bản đồ thì mọi chuyển động tự động dừng.
import { useCallback, useEffect, useRef, useState } from 'react'
import type { MapInstance } from 'react-map-gl/maplibre'
import { AIRPORT_VIEW, FOCUS_VIEW, ORBIT_DEG_PER_S, PRESENT_VIEW } from '../config'

type Bounds = [[number, number], [number, number]]
type Padding = () => { top: number; bottom: number; left: number; right: number }

export function useAirportCamera(map: MapInstance | null, bounds: Bounds, padding: Padding) {
  const [orbiting, setOrbiting] = useState(false)
  const saved = useRef<{ center: [number, number]; zoom: number } | null>(null)
  const timer = useRef<number | undefined>(undefined)
  const [[west, south], [east, north]] = bounds

  const cancelFlight = useCallback(() => window.clearTimeout(timer.current), [])

  useEffect(() => {
    if (!map) return
    const stop = () => {
      cancelFlight()
      setOrbiting(false)
    }
    const canvas = map.getCanvasContainer()
    const events = ['mousedown', 'wheel', 'touchstart'] as const
    events.forEach((e) => canvas.addEventListener(e, stop, { passive: true }))
    return () => {
      cancelFlight()
      events.forEach((e) => canvas.removeEventListener(e, stop))
    }
  }, [map, cancelFlight])

  useEffect(() => {
    if (!map || !orbiting) return
    let last: number | undefined
    let frame = requestAnimationFrame(function turn(now) {
      if (last !== undefined)
        map.setBearing(map.getBearing() + (ORBIT_DEG_PER_S * (now - last)) / 1000)
      last = now
      frame = requestAnimationFrame(turn)
    })
    return () => cancelAnimationFrame(frame)
  }, [map, orbiting])

  // khung theo UAV, chừa chỗ cho các bảng nổi
  function focus(pitch: number, duration: number) {
    map?.flyTo({
      center: [(west + east) / 2, (south + north) / 2],
      zoom: FOCUS_VIEW.zoom,
      bearing: FOCUS_VIEW.bearing,
      pitch,
      padding: padding(),
      // UAV ở trên cao nên hạ tâm xuống cho khỏi lấp sau thẻ cảnh báo; màn thấp thì không hạ
      offset: [window.innerWidth * 0.015, Math.max(0, (window.innerHeight - 720) / 4)],
      duration,
    })
  }

  return {
    orbiting,
    toggleOrbit() {
      cancelFlight()
      map?.stop()
      setOrbiting((on) => !on)
    },
    enter(pitch: number) {
      if (!map) return
      // chỉ nhớ khung khi đang phẳng, để không ghi đè bằng khung đang bay dở
      if (!saved.current || map.getPitch() === 0) {
        const { lng, lat } = map.getCenter()
        saved.current = { center: [lng, lat], zoom: map.getZoom() }
      }
      map.flyTo({
        center: AIRPORT_VIEW.center,
        zoom: AIRPORT_VIEW.zoom,
        bearing: AIRPORT_VIEW.bearing,
        pitch,
        duration: 1800,
      })
      timer.current = window.setTimeout(() => focus(pitch, 3000), 1800 + FOCUS_VIEW.hold_ms)
    },
    present(on: boolean) {
      if (!map) return
      cancelFlight()
      setOrbiting(false)
      if (!on) return focus(map.getPitch(), 1200)
      // bảng trái và khung đề xuất đã ẩn: chỉ còn chừa thẻ cảnh báo và cột phải
      const k = Math.min(1, window.innerWidth / 1440, window.innerHeight / 900)
      map.easeTo({
        center: PRESENT_VIEW.center,
        zoom: PRESENT_VIEW.zoom,
        bearing: PRESENT_VIEW.bearing,
        padding: { top: 230 * k, right: 380 * k, bottom: 40, left: 40 },
        duration: 1200,
      })
    },
    leave() {
      cancelFlight()
      setOrbiting(false)
      if (!map) return
      const flat = { pitch: 0, bearing: 0, padding: { top: 0, bottom: 0, left: 0, right: 0 } }
      // giữ khung cũ tới khi về đến nơi: bấm lần nữa giữa đường vẫn về đúng chỗ
      map.easeTo({ ...flat, ...saved.current })
      map.once('moveend', () => {
        if (map.getPitch() === 0) saved.current = null
      })
    },
  }
}
