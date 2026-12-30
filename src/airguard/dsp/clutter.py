"""Static clutter suppression for UL-SRS channel matrices (#73).

Implements two methods on complex channel tensors ``h[..., K, M]``:

* ``"gram_svd"``: removes the top ``rank`` dominant singular components via
  Hermitian eigendecomposition of the Gram matrix (``H^H H`` when ``M <= K``,
  or ``H H^H`` when ``K < M``). Mathematically equivalent to truncated SVD
  (Henninger et al. 2023/2024, doi:10.1109/6GNet58894.2023.10317672;
  Gurung et al. 2026, arXiv:2608.05826, Sec. V-B) while running ~2.5x faster
  than full ``np.linalg.svd``. Supports ``rank = 0`` (no-op) for E2 ablations.
* ``"mean"``: subtracts the slow-time mean across axis ``m`` (baseline for
  constant DC static clutter).
"""

from __future__ import annotations

import operator

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.linalg import eigh as sp_eigh
from scipy.linalg.blas import zherk

SUPPORTED_CLUTTER_METHODS = ("gram_svd", "mean")


def _non_negative_int(name: str, value: object) -> int:
    if isinstance(value, bool):
        raise TypeError(f"{name} must be an integer, got bool {value!r}")
    try:
        result = operator.index(value)
    except TypeError:
        raise TypeError(
            f"{name} must be an integer, got {type(value).__name__} {value!r}"
        ) from None
    if result < 0:
        raise ValueError(f"{name} must be >= 0, got {result!r}")
    return result


def suppress_clutter(
    h: ArrayLike,
    *,
    method: str,
    rank: int = 1,
) -> NDArray[np.complex128]:
    """Remove static clutter from channel matrix ``h[..., K, M]`` in ``complex128``.

    Args:
        h: Complex channel tensor with trailing axes ``(K, M)`` (tones, SRS occasions).
        method: ``"gram_svd"`` (subspace projection via Gram matrix ``eigh``) or
            ``"mean"`` (slow-time DC mean subtraction).
        rank: Number of dominant singular components to remove when
            ``method == "gram_svd"`` (``0 <= rank < min(K, M)``; ``0`` returns a copy).

    Returns:
        Clutter-suppressed ``complex128`` array with the same shape as ``h``.

    Raises:
        TypeError: Invalid ``method`` or ``rank`` type.
        ValueError: ``h.ndim < 2``, empty or non-finite ``h``, unsupported ``method``,
            or ``rank`` outside ``[0, min(K, M) - 1]``.
    """
    if not isinstance(method, str):
        raise TypeError(f"method must be a string, got {type(method).__name__} {method!r}")
    if method not in SUPPORTED_CLUTTER_METHODS:
        raise ValueError(
            f"Unsupported clutter method: {method!r} (expected one of {SUPPORTED_CLUTTER_METHODS})"
        )
    r = _non_negative_int("rank", rank)

    h_arr = np.asarray(h, dtype=np.complex128)
    if h_arr.ndim < 2:
        raise ValueError(f"h must have at least 2 dimensions (..., K, M), got shape {h_arr.shape}")
    num_tones, num_srs = h_arr.shape[-2], h_arr.shape[-1]
    if num_tones == 0 or num_srs == 0:
        raise ValueError(f"Trailing dimensions (K, M) of h must be non-empty, got {h_arr.shape}")
    if not np.all(np.isfinite(h_arr)):
        raise ValueError("h must contain only finite values (no NaN or Inf)")

    if method == "mean":
        return h_arr - np.mean(h_arr, axis=-1, keepdims=True)

    # method == "gram_svd"
    min_dim = min(num_tones, num_srs)
    if r >= min_dim:
        raise ValueError(f"rank must be < min(K, M) = {min_dim}, got {r}")
    if r == 0:
        return h_arr.copy()

    # Project out top-r singular subspace using the smaller Gram matrix (M x M when M <= K,
    # K x K when K < M) via Hermitian rank-k update (BLAS zherk) and partial eigendecomposition.
    # Ref: Gurung et al. (2026), arXiv:2608.05826, Sec. V-B.
    orig_shape = h_arr.shape
    h_batch = np.ascontiguousarray(h_arr.reshape(-1, num_tones, num_srs), dtype=np.complex128)
    out = np.empty_like(h_batch)

    if num_srs <= num_tones:
        for i in range(h_batch.shape[0]):
            a = h_batch[i]
            # a.T is (M, K) Fortran-contiguous; zherk gives a.T @ a.T^H = (a^H @ a)^T
            gram = zherk(1.0, a.T, trans=0, lower=0)
            np.conj(gram, out=gram)
            _, v_r = sp_eigh(
                gram,
                lower=False,
                subset_by_index=[num_srs - r, num_srs - 1],
                check_finite=False,
            )
            out[i] = a - (a @ v_r) @ np.conj(v_r.T)
    else:
        for i in range(h_batch.shape[0]):
            a = h_batch[i]
            gram = zherk(1.0, a, trans=0, lower=0)
            _, u_r = sp_eigh(
                gram,
                lower=False,
                subset_by_index=[num_tones - r, num_tones - 1],
                check_finite=False,
            )
            out[i] = a - u_r @ (np.conj(u_r.T) @ a)

    return out.reshape(orig_shape)
