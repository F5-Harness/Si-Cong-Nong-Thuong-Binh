"""Signal processing module: clutter suppression, Range-Doppler maps, and detection.

Owner: @PasserineVKK.
"""

from airguard.dsp.clutter import SUPPORTED_CLUTTER_METHODS, suppress_clutter
from airguard.dsp.detect import detect, estimate_aoa
from airguard.dsp.range_doppler import (
    SUPPORTED_FFT_DTYPES,
    SUPPORTED_WINDOWS,
    RangeDopplerMap,
    RangeDopplerSpectrum,
    range_doppler,
    range_doppler_axes,
    range_doppler_spectrum,
)

__all__ = [
    "SUPPORTED_CLUTTER_METHODS",
    "SUPPORTED_FFT_DTYPES",
    "SUPPORTED_WINDOWS",
    "RangeDopplerMap",
    "RangeDopplerSpectrum",
    "detect",
    "estimate_aoa",
    "range_doppler",
    "range_doppler_axes",
    "range_doppler_spectrum",
    "suppress_clutter",
]
