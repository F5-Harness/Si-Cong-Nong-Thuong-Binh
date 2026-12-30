// Đốm sáng mờ dần từ tâm ra mép, dùng cho quầng đèn và vũng sáng trên mặt đất
import { ScatterplotLayer } from '@deck.gl/layers'

export class GlowLayer<T = unknown> extends ScatterplotLayer<T> {
  static layerName = 'GlowLayer'

  getShaders() {
    return {
      ...super.getShaders(),
      inject: {
        'fs:DECKGL_FILTER_COLOR':
          'float fade = 1.0 - min(length(geometry.uv), 1.0); color.a *= fade * fade;',
      },
    }
  }
}
