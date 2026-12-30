// Mô hình .glb mang sẵn bảng màu của giao diện tối; giao diện sáng thay ảnh bảng màu bằng bản ban ngày
import type { UpdateParameters } from '@deck.gl/core'
import { ScenegraphLayer } from '@deck.gl/mesh-layers'
import { DAY_PAINT, daySwatches } from './dayPaint'

type Props = Record<string, unknown>
interface Material {
  getResourceBindings: () => Props
  shaderInputs: { getUniformValues: () => { pbrMaterial?: Props } }
  setProps: (props: { pbrMaterial: Props }) => void
}
// ở ngoài lớp: deck.gl tạo đối tượng lớp mới mỗi lần vẽ, trường của lớp sẽ mất màu gốc
const night = new WeakMap<Material, Props>()

export class PaintedScenegraphLayer<T = unknown> extends ScenegraphLayer<T, { day: boolean }> {
  static layerName = 'PaintedScenegraphLayer'

  updateState(params: UpdateParameters<this>) {
    super.updateState(params)
    const { materials } = this.state as unknown as { materials: Material[] | null }
    for (const m of materials ?? []) {
      if (!night.has(m))
        night.set(m, {
          pbr_baseColorSampler: m.getResourceBindings().pbr_baseColorSampler,
          emissiveFactor: m.shaderInputs.getUniformValues().pbrMaterial!.emissiveFactor,
        })
      m.setProps({
        pbrMaterial: this.props.day
          ? { pbr_baseColorSampler: this.dayTexture(), emissiveFactor: [0, 0, 0] }
          : night.get(m)!,
      })
    }
  }

  private dayTexture() {
    const state = this.state as unknown as { day?: unknown }
    state.day ??= this.context.device.createTexture({
      width: Object.keys(DAY_PAINT).length,
      height: 1,
      data: daySwatches(),
      sampler: { minFilter: 'nearest', magFilter: 'nearest' },
    })
    return state.day
  }
}
