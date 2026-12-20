"""
HoloStare-M64 staring algorithm, shared by the controller (m64_control.py) and the simulator
(rf2/staring_sim.py), so the simulation runs the exact code the hardware uses.

Staring = measure the user's own wavefront at every element, then transmit its phase conjugate.
It needs no position, no beam codebook and no far/near-field assumption, so it works at 30 m
and at 3 km alike, and in multipath it focuses through the reflections.

The array has one RF port (all 64 chains meet in the Wilkinson tree), so the per-element
channel cannot be read directly.  It is recovered by **Hadamard sounding**:

  * while the user sends its uplink pilot (5G SRS), the phase shifters play 64 frames; in frame
    k element n has phase 0 or 180 deg = row k of a 64 x 64 Hadamard matrix H;
  * the receiver measures the complex pilot amplitude y_k on every subcarrier of each frame;
  * since H^T H = 64 I, the per-element channel is g = H^T y / 64.

All 64 LNAs stay on in every frame, so the measurement noise is the LNAs' own, not the
combiner loss and the receiver's noise figure as in one-element-at-a-time muting (~10 dB better).
A reference frame (the current beam) is repeated every 8 frames; its phase tracks the common
phase drift (Doppler, oscillator offset) across the 73-frame sequence, which is removed before
the inversion.
"""
import numpy as np

NE = 64
BITS = 6
REF_EVERY = 8


def hadamard(n=NE):
    h = np.array([[1]])
    while h.shape[0] < n:
        h = np.block([[h, h], [h, -h]])
    return h


HAD = hadamard()


def sounding_plan(ref_codes):
    """-> (codes (73, 64) ints, is_ref (73,) bool, had_row (73,) int or -1)."""
    codes, is_ref, row = [], [], []
    ref_codes = np.asarray(ref_codes, int) % 2 ** BITS
    for k in range(NE):
        if k % REF_EVERY == 0:
            codes.append(ref_codes); is_ref.append(True); row.append(-1)
        codes.append(np.where(HAD[k] > 0, 0, 2 ** (BITS - 1))); is_ref.append(False); row.append(k)
    codes.append(ref_codes); is_ref.append(True); row.append(-1)
    return np.array(codes), np.array(is_ref), np.array(row)


def estimate_channel(y, is_ref, row):
    """y: (frames, K) complex pilot amplitudes per frame and subcarrier.
    Returns (g_hat (64, K), common phase track (frames,) in rad)."""
    y = np.asarray(y, complex)
    if y.ndim == 1:
        y = y[:, None]
    fr = np.arange(len(y))
    ri = fr[is_ref]
    y0 = y[ri[0]]
    ph = np.unwrap([np.angle(np.vdot(y0, y[i])) for i in ri])
    phi = np.interp(fr, ri, ph)
    yc = y * np.exp(-1j * phi)[:, None]
    had = ~is_ref
    g = HAD[row[had]].T @ yc[had] / NE
    return g, phi


def stare_weights(g_hat):
    """Best single analog weight vector for the whole band: principal eigenvector of
    sum_f conj(g(f)) g(f)^T (maximises the band-average power at the user).  Phase only."""
    R = np.conj(g_hat) @ g_hat.T
    w, v = np.linalg.eigh(R)
    return v[:, -1]


def to_codes(phase):
    return np.round(np.mod(phase, 2 * np.pi) / (2 * np.pi) * 2 ** BITS).astype(int) % 2 ** BITS


def stare_codes(g_hat):
    return to_codes(np.angle(stare_weights(g_hat)))


class Tracker:
    """Staring over time: averages the measured spatial covariance over successive soundings
    (exponential memory), so the weights follow the user's direction and its multipath
    clusters rather than the instantaneous fading, which decorrelates within a few ms for a
    fast car.  memory = 0 gives the plain instantaneous phase conjugate."""

    def __init__(self, memory=0.8):
        self.memory, self.R = memory, None

    def update(self, g_hat):
        R = np.conj(g_hat) @ g_hat.T
        R = R / np.trace(R).real
        self.R = R if self.R is None else self.memory * self.R + (1 - self.memory) * R
        return to_codes(np.angle(np.linalg.eigh(self.R)[1][:, -1]))
