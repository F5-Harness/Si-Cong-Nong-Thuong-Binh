import { hexToRgb } from './colors'

// Màu ban ngày của mô hình. Cùng tên, cùng thứ tự với palette() trong scripts/build_airport.py
export const DAY_PAINT: Record<string, string> = {
  wall: '#d3dbe5',
  slab: '#c9d3df',
  roof: '#f4f7fa',
  hangar_roof: '#aebccd',
  rib: '#b4c1d1',
  warm: '#6f9cc4', // ban ngày cửa sổ là kính, không sáng đèn
  warm_dim: '#7fa6c9',
  cool: '#8fb1cf',
  skylight: '#8fb1cf',
  body: '#ffffff',
  belly: '#c3cedb',
  wing: '#cfd8e3',
  tail: '#0e7490',
  dark: '#33425a',
  amber: '#e0a21b',
  red: '#d3203f',
  green: '#1f9d62',
  white_light: '#ffffff',
  lamp: '#e8ecf1',
  concrete: '#b9c4d1',
  pad: '#c9d3df',
  steel: '#7f90a6',
  band: '#0e7490',
  panel: '#ffffff',
  signal: '#0e7490',
  leaf: '#6f9a78',
  trunk: '#7a6a58',
}
export const daySwatches = () =>
  new Uint8Array(Object.values(DAY_PAINT).flatMap((hex) => [...hexToRgb(hex), 255]))
