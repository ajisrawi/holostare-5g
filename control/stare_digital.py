"""
HoloStare-D64 digital staring: every element has its own ADC and DAC, so the array sees every
phone's full wavefront in every symbol and serves all of them at the same time.

Per uplink sounding (5G SRS; phones share one OFDM symbol on interleaved combs / cyclic shifts):
  1. channel   h_u[n, f]   per user u, element n, subband f        (srs_extract)
  2. 4D fix    azimuth, elevation from the spatial covariance,
               range from the delay across the band (coarse range from timing advance),
               time = the sounding instant                          (locate)
  3. downlink  regularised zero-forcing precoder per subband: every phone gets its own
               wavefront-matched signal at once, with the others' signals cancelled at it   (rzf)
  4. uplink    MMSE combiner per subband (mmse)
  5. tracking  alpha-beta filter on each phone's 3-D position (Track)

No beam codebook, no beam sweep, no steering: the weights are the measured wavefronts.
Coordinates: metres, panel frame, x right, y up, z out of the panel; origin at the centre.
"""
import numpy as np

C0 = 299792458.0
N, DX, DY, NE = 8, 0.042, 0.046, 64
_r, _c = np.divmod(np.arange(NE), N)
POS = np.stack([(_c - 3.5) * DX, (3.5 - _r) * DY, np.zeros(NE)], 1)


# ------------------------------------------------------------------------------ 1. channel
def srs_extract(Y, pilot, comb, n_sub):
    """Y: (64, n_sc) one received SRS symbol after the FFT (TA-aligned), pilot: (n_sc,) the
    user's pilot (zero off its comb), comb: indices of the user's subcarriers.
    Returns h (64, n_sub): least-squares channel averaged into n_sub subbands."""
    h = Y[:, comb] / pilot[comb]
    edges = np.linspace(0, Y.shape[1], n_sub + 1)
    band = np.digitize(comb, edges) - 1
    return np.stack([h[:, band == b].mean(1) for b in range(n_sub)], 1)


# ---------------------------------------------------------------------------- 2. 4D fix
def steering(u, v, f0):
    k = 2 * np.pi * f0 / C0
    return np.exp(1j * k * (np.outer(u, POS[:, 0]) + np.outer(v, POS[:, 1])))       # (G, 64)


_GRID = None


def _grid(f0):
    global _GRID
    if _GRID is None or _GRID[0] != f0:
        g = np.linspace(-0.98, 0.98, 197)
        U, V = np.meshgrid(g, g)
        m = U ** 2 + V ** 2 < 0.97
        _GRID = (f0, U[m], V[m], steering(U[m], V[m], f0))
    return _GRID[1:]


def locate(h, freqs, r_coarse, window=None):
    """h (64, K) one user's measured channel. Returns dict(u, v, az, el, range, pos).
    Angle: peak of a^H R a with R the band-summed spatial covariance (coarse grid + refine).
    Range: peak of |sum_f (a^H h(f)) e^{+j 2 pi f r / c}| within +-window of the coarse
    (timing-advance) range; the default window is just under half the range ambiguity c/df."""
    f0 = freqs.mean()
    if window is None:                       # stay inside one range ambiguity c / (2 df)
        window = 0.47 * C0 / (freqs[1] - freqs[0])
    R = h @ h.conj().T
    gu, gv, A = _grid(f0)
    p = np.real(np.einsum('gn,nm,gm->g', A.conj(), R, A))
    u, v = gu[np.argmax(p)], gv[np.argmax(p)]
    for step in (0.004, 0.0005):
        du = np.arange(-5, 6) * step
        U, V = np.meshgrid(u + du, v + du)
        A2 = steering(U.ravel(), V.ravel(), f0)
        p2 = np.real(np.einsum('gn,nm,gm->g', A2.conj(), R, A2))
        u, v = U.ravel()[np.argmax(p2)], V.ravel()[np.argmax(p2)]
    a = steering([u], [v], f0)[0]
    s = a.conj() @ h                                                              # (K,)
    r = r_coarse + np.arange(-window, window, 0.5)
    q = np.abs(np.exp(2j * np.pi * np.outer(r, freqs) / C0) @ s)
    i = int(np.argmax(q))
    if 0 < i < len(q) - 1:                                                         # parabolic
        d = 0.5 * (q[i - 1] - q[i + 1]) / (q[i - 1] - 2 * q[i] + q[i + 1])
        rr = r[i] + d * 0.5
    else:
        rr = r[i]
    w = np.sqrt(max(1 - u * u - v * v, 0))
    return dict(u=u, v=v, az=np.degrees(np.arctan2(u, w)), el=np.degrees(np.arcsin(v)), range=rr,
                pos=rr * np.array([u, v, w]))


# ------------------------------------------------------------------------- 3./4. weights
def rzf(H, alpha):
    """H (U, 64) downlink channel rows for one subband -> W (64, U).
    Each phone's stream gets equal power (unit columns), then the whole precoder is scaled so the
    busiest element runs at full power (per-element PA limit)."""
    W = H.conj().T @ np.linalg.inv(H @ H.conj().T + alpha * np.eye(len(H)))
    W = W / np.linalg.norm(W, axis=0, keepdims=True)
    return W / np.sqrt(np.max(np.sum(np.abs(W) ** 2, 1)))


def schedule(H, max_group=8, max_corr=0.6):
    """Group phones that can share a slot: greedy, strongest first, a phone joins a group only if
    its wavefront correlation with every member is below max_corr.  H: list of (64, K).
    Returns a list of groups (lists of phone indices); groups take turns slot by slot."""
    n = [h / np.linalg.norm(h) for h in H]
    corr = np.array([[abs(np.vdot(a.ravel(), b.ravel())) for b in n] for a in n])
    order = np.argsort([-np.linalg.norm(h) for h in H])
    groups = []
    for u in order:
        for g in groups:
            if len(g) < max_group and all(corr[u, v] < max_corr for v in g):
                g.append(int(u)); break
        else:
            groups.append([int(u)])
    return groups


def mrt(h):
    """single-phone conjugate (every element at full power, phase = -arg h)."""
    return np.exp(-1j * np.angle(h))


def mmse(H, noise):
    """uplink combiner for one subband: H (64, U) -> V (64, U); u's stream = V[:, u]^H y."""
    return np.linalg.solve(H @ H.conj().T + noise * np.eye(H.shape[0]), H)


# ------------------------------------------------------------------------------ 5. tracking
class Track:
    """alpha-beta filter on position; predicts where the phone is between soundings."""

    def __init__(self, pos, t, alpha=0.5, beta=0.15):
        self.p, self.v, self.t, self.a, self.b = np.asarray(pos, float), np.zeros(3), t, alpha, beta

    def update(self, pos, t):
        dt = max(t - self.t, 1e-6)
        pred = self.p + self.v * dt
        res = np.asarray(pos) - pred
        self.p = pred + self.a * res
        self.v = self.v + self.b * res / dt
        self.t = t
        return self.p
