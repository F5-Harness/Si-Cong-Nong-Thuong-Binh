// Trích dữ liệu sân bay Tân Sơn Nhất từ OpenStreetMap (ODbL) thành file nhỏ cho cảnh 3D.
// Chạy: node scripts/build-airport.mjs [file-overpass.json]   (bỏ trống thì tải từ Overpass)
import { readFile, writeFile } from 'node:fs/promises'

const BBOX = '10.795,106.625,10.840,106.690'
const QUERY = `[out:json][timeout:60];(way["aeroway"](${BBOX});way["building"](${BBOX}););out tags geom;`
const RING_M = 200 // chỉ giữ nhà ngoài hàng rào trong khoảng này
// Chiều cao phần lớn không có trong OSM nên là ƯỚC LƯỢNG để minh họa
const M_PER_LEVEL = 4
const DEFAULT_HEIGHT_M = { terminal: 16, hangar: 15, inside: 7, outside: 6 }

async function load(path) {
  if (path) return JSON.parse(await readFile(path, 'utf8'))
  const res = await fetch('https://overpass-api.de/api/interpreter', {
    method: 'POST',
    headers: { 'User-Agent': 'generic-client/1.0' },
    body: new URLSearchParams({ data: QUERY }),
  })
  if (!res.ok) throw new Error(`Overpass trả HTTP ${res.status}`)
  return res.json()
}

const line = (el) => el.geometry.map((p) => [+p.lon.toFixed(6), +p.lat.toFixed(6)])

const kx = 111320 * Math.cos((10.818 * Math.PI) / 180)
const ky = 110574
const toM = ([lon, lat]) => [lon * kx, lat * ky]

function inside([x, y], ring) {
  let hit = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i]
    const [xj, yj] = ring[j]
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) hit = !hit
  }
  return hit
}

function distanceToRing([x, y], ring) {
  let best = Infinity
  for (let i = 1; i < ring.length; i++) {
    const [ax, ay] = ring[i - 1]
    const [bx, by] = ring[i]
    const len2 = (bx - ax) ** 2 + (by - ay) ** 2
    const t = len2 ? Math.max(0, Math.min(1, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / len2)) : 0
    best = Math.min(best, Math.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay)))
  }
  return best
}

const centroid = (pts) => [
  pts.reduce((s, p) => s + p[0], 0) / pts.length,
  pts.reduce((s, p) => s + p[1], 0) / pts.length,
]

const { elements } = await load(process.argv[2])
const ways = elements.filter((e) => e.type === 'way' && e.geometry && e.tags)
const fence = ways.find((e) => e.tags.aeroway === 'aerodrome')
if (!fence) throw new Error('Không thấy đa giác sân bay (aeroway=aerodrome)')
const ring = line(fence).map(toM)

const out = {
  source: '© OpenStreetMap contributors (ODbL)',
  note: 'Chiều cao nhà phần lớn là ước lượng, chỉ để minh họa',
  runways: [],
  taxiways: [],
  aprons: [],
  buildings: [],
  towers: [],
  jetBridges: [],
  // gốc đặt file mô hình airport.glb (mét đông/bắc quanh điểm này)
  anchor: [106.652, 10.8188],
}

for (const el of ways) {
  const { aeroway, building, man_made, name, ref, width, height } = el.tags
  const points = line(el)
  if (aeroway === 'runway') {
    out.runways.push({ ref, width_m: Number(width ?? 45), path: points })
  } else if (aeroway === 'taxiway' || aeroway === 'taxilane') {
    out.taxiways.push({ path: points })
  } else if (aeroway === 'jet_bridge') {
    out.jetBridges.push({ path: points })
  } else if (aeroway === 'apron') {
    out.aprons.push({ polygon: points })
  } else if (man_made === 'tower' && /control/i.test(name ?? '')) {
    const [lon, lat] = centroid(points.slice(0, -1))
    out.towers.push({ name, position: [+lon.toFixed(6), +lat.toFixed(6)] })
  } else if (aeroway === 'terminal' || aeroway === 'hangar' || building) {
    const kind = aeroway === 'terminal' || aeroway === 'hangar' ? aeroway : null
    const c = toM(centroid(points))
    const isInside = inside(c, ring)
    if (!kind && !isInside && distanceToRing(c, ring) > RING_M) continue
    const levels = Number(el.tags['building:levels'])
    const height_m =
      Number(height) ||
      (levels ? levels * M_PER_LEVEL + 3 : DEFAULT_HEIGHT_M[kind ?? (isInside ? 'inside' : 'outside')])
    out.buildings.push({
      kind: kind ?? (isInside ? 'inside' : 'outside'),
      ...(kind === 'terminal' && name ? { name } : {}),
      height_m,
      polygon: points,
    })
  }
}

const target = new URL('../src/map/tsn-airport.json', import.meta.url)
await writeFile(target, `${JSON.stringify(out)}\n`)
console.log(
  Object.fromEntries(Object.entries(out).filter(([, v]) => Array.isArray(v)).map(([k, v]) => [k, v.length])),
)
