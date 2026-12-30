"""Signal processing: 2D Range-Doppler.

SVD clutter removal and CFAR detection are not merged yet (PR #97).

Owner: @PasserineVKK.
"""

from airguard.dsp.range_doppler import (
    RangeDopplerMap,
    RangeDopplerSpectrum,
    range_doppler,
    range_doppler_axes,
    range_doppler_spectrum,
)

__all__ = [
    "RangeDopplerMap",
    "RangeDopplerSpectrum",
    "range_doppler",
    "range_doppler_axes",
    "range_doppler_spectrum",
]
