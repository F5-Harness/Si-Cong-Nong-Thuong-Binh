// Ánh sáng cho cảnh 3D: nắng ấm từ một phía, ánh xanh hắt lại để khối có mặt sáng mặt tối
import { AmbientLight, DirectionalLight, LightingEffect } from '@deck.gl/core'

const night = new LightingEffect({
  ambient: new AmbientLight({ color: [150, 180, 255], intensity: 0.8 }),
  sun: new DirectionalLight({ color: [255, 226, 190], intensity: 3.2, direction: [1.2, 0.9, -1.1] }),
  fill: new DirectionalLight({ color: [110, 150, 255], intensity: 1.1, direction: [-1, -0.6, -0.6] }),
})

const day = new LightingEffect({
  ambient: new AmbientLight({ color: [235, 242, 255], intensity: 2.1 }),
  sun: new DirectionalLight({ color: [255, 246, 230], intensity: 3.4, direction: [1.2, 0.9, -1.1] }),
  fill: new DirectionalLight({ color: [200, 220, 255], intensity: 0.7, direction: [-1, -0.6, -0.6] }),
})
// deck.gl nhận ra hiệu ứng theo id: trùng id thì nó ghi đè đèn của cái này lên cái kia
night.id = 'night'
day.id = 'day'
export const sceneLighting = { light: day, dark: night }
