// Ánh sáng cho cảnh 3D: nắng ấm từ một phía, ánh xanh hắt lại để khối có mặt sáng mặt tối
import { AmbientLight, DirectionalLight, LightingEffect } from '@deck.gl/core'

export const sceneLighting = new LightingEffect({
  ambient: new AmbientLight({ color: [150, 180, 255], intensity: 0.8 }),
  sun: new DirectionalLight({ color: [255, 226, 190], intensity: 3.2, direction: [1.2, 0.9, -1.1] }),
  fill: new DirectionalLight({ color: [110, 150, 255], intensity: 1.1, direction: [-1, -0.6, -0.6] }),
})
