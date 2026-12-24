"""The sound storage of the voice synth's final bank, stage 1 (2026-12-20): whole-number decoders a ColdFire can match bit for bit, and the PC's encoder.

4-bit pieces: fixed linear prediction of order 8 a piece, a 4-bit code a sample, a step that follows the sound (ADPCM: Cummiskey, Jayant, Flanagan, BSTJ 52, 1973; see CREDITS.md).
decode, for every code q = -8..7 (two a byte, the low half first), with y[-1..-8] = 0 and idx = the piece's first step:
    p   = (a[0]*y[n-1] + ... + a[7]*y[n-8] + 2048) >> 12            32-bit sums; a = 16-bit numbers, 4096 = 1.0; the encoder has checked that the sum never overflows
    y   = limit16(p + (((2*q + 1) * STEP[idx]) >> 4))                >> rounds down (arithmetic shift)
    idx = limit(idx + MOVE[|2q+1| >> 1], 0, 255)
8-bit pieces (Classic): a 256-word table, then the pre-emphasis taken off again:  s = MU[byte] + ((3482 * s + 2048) >> 12);  y = limit16((s + 4) >> 3)
The decoder is the format; the encoder may get better without changing it. It tries every code for the BEAM best candidates so far and keeps the ones whose error, weighted so that it hides under the
voice (noise follows the formants, GAMMA), is least.   Our own code (Digivoice, AGPL-3.0-or-later)."""
import numpy as np
ORDER, NSTEP, RATIO = 8, 256, 1.0415
STEP = np.array([max(i + 1, int(round(1.5 * RATIO ** i))) for i in range(NSTEP)], np.int64)                 # in eighths of a 16-bit step: 1 .. about 48,000
MOVE = np.array([-2, -2, -2, -2, 3, 4, 11, 13], np.int64)
PE12 = 3482                                                         # 0.85 in 1/4096ths
def mu_table(g):
    """the 8-bit codes -128..127 -> whole numbers, scaled by g (16-bit units x 8)"""
    b = np.arange(-128, 128) / 127.0
    return np.round(np.sign(b) * np.expm1(np.abs(b) * np.log1p(255.0)) / 255.0 * g).astype(np.int64)
def lpc(x):
    """-> 8 prediction numbers, 4096 = 1.0"""
    x = np.asarray(x, float); n = len(x); r = np.array([x[:n - k] @ x[k:] for k in range(ORDER + 1)]); r *= np.exp(-.5 * (2 * np.pi * 20 / 24000 * np.arange(ORDER + 1)) ** 2); r[0] = r[0] * 1.00003 + 1
    return np.clip(np.round(np.linalg.solve(r[np.abs(np.subtract.outer(np.arange(ORDER), np.arange(ORDER)))], r[1:]) * 4096), -32767, 32767).astype(np.int64)
def decode4(codes, a, idx):
    """codes: -8..7 -> 16-bit sound. Plain Python whole numbers: the meaning of the format"""
    y = [0] * ORDER; a = [int(v) for v in a]; S = STEP.tolist(); M = MOVE.tolist(); big = 0
    for q in codes.tolist():
        s = 2048
        for k in range(ORDER): s += a[k] * y[-1 - k]
        big = max(big, abs(s)); o = 2 * q + 1; v = (s >> 12) + ((o * S[idx]) >> 4); y.append(32767 if v > 32767 else -32768 if v < -32768 else v); idx += M[abs(o) >> 1]; idx = 0 if idx < 0 else 255 if idx > 255 else idx
    assert big < 2 ** 31, "a prediction sum would not fit 32 bits"
    return np.array(y[ORDER:], np.int64)
def decode8(b, g):
    T = mu_table(g).tolist(); s = 0; out = []
    for c in np.asarray(b, np.int64).tolist(): s = T[c + 128] + ((PE12 * s + 2048) >> 12); assert abs(PE12 * s) < 2 ** 31; v = (s + 4) >> 3; out.append(32767 if v > 32767 else -32768 if v < -32768 else v)
    return np.array(out, np.int64)
def encode4(X, gamma=.6, beam=12):
    """a list of 16-bit sounds -> [(codes, a, first step, decoded)]; all pieces at the same time"""
    N = len(X); L = np.array([len(x) for x in X]); od = np.argsort(-L); A = np.array([lpc(X[i]) for i in od]); n = L.max(); Z = np.zeros((n, N), np.int64)
    for c, i in enumerate(od): Z[:L[i], c] = X[i]
    L = L[od]; K = beam; W = (A / 4096.) * gamma ** np.arange(1, ORDER + 1); Q = np.arange(-8, 8); O = 2 * Q + 1; MV = MOVE[np.abs(O) >> 1]; U = (np.arange(N)[:, None])
    res = np.array([np.sqrt(np.mean((Z[ORDER:l, c] - sum(A[c, k] / 4096. * Z[ORDER - 1 - k:l - 1 - k, c] for k in range(ORDER)))[:2400] ** 2)) + 1 for c, l in enumerate(L)]); i0 = np.clip(np.searchsorted(STEP, res * 2), 0, 255)
    y = np.zeros((N, K, ORDER), np.int64); e = np.zeros((N, K, ORDER)); idx = np.repeat(i0[:, None], K, 1); cost = np.full((N, K), np.inf); cost[:, 0] = 0.; back = np.zeros((n, N, K), np.int8); code = np.zeros((n, N, K), np.int8); fin = np.zeros((N,), int)
    m = N
    for t in range(n):
        while m and L[m - 1] <= t: fin[m - 1] = int(np.argmin(cost[m - 1])); m -= 1
        y_, e_, ix, co = y[:m], e[:m], idx[:m], cost[:m]; p = (np.einsum("nk,nbk->nb", A[:m], y_) + 2048) >> 12; v = np.clip(p[..., None] + ((O * STEP[ix][..., None]) >> 4), -32768, 32767); d = v - Z[t, :m, None, None]
        w = d - np.einsum("nk,nbk->nb", W[:m], e_)[..., None]; c = (co[..., None] + w * w).reshape(m, -1); b = np.argpartition(c, K, 1)[:, :K]; u = U[:m]; par, q = b >> 4, b & 15
        cost[:m] = c[u, b]; cost[:m] -= cost[:m].min(1, keepdims=True); back[t, :m], code[t, :m] = par, Q[q]; y[:m] = np.concatenate([v[u, par, q][..., None], y_[u, par][..., :-1]], -1); e[:m] = np.concatenate([d[u, par, q][..., None].astype(float), e_[u, par][..., :-1]], -1); idx[:m] = np.clip(ix[u, par] + MV[q], 0, 255)
    while m: fin[m - 1] = int(np.argmin(cost[m - 1])); m -= 1
    out = [None] * N
    for c, i in enumerate(od):
        k = fin[c]; s = np.zeros(L[c], np.int64)
        for t in range(L[c] - 1, -1, -1): s[t] = code[t, c, k]; k = back[t, c, k]
        out[i] = (s, A[c], int(i0[c]), decode4(s, A[c], int(i0[c])))
    return out
def encode8(x, peak=None):
    """16-bit sound -> (bytes as -127..127, g, decoded)"""
    x = np.asarray(x, float); h = np.append(x[0], x[1:] - .85 * x[:-1]) * 8; g = int(round(np.abs(h).max() / .98)); T = mu_table(g); s = 0; out = np.zeros(len(x), np.int64)
    for i, v in enumerate((x * 8).tolist()): want = v - ((PE12 * s + 2048) >> 12); c = int(np.argmin(np.abs(T[1:] - want))) + 1; out[i] = c - 128; s = int(T[c]) + ((PE12 * s + 2048) >> 12)
    return out, g, decode8(out, g)
def pack4(q): q = np.append(np.asarray(q, np.int64), np.zeros(len(q) & 1, np.int64)) & 15; return (q[0::2] | q[1::2] << 4).astype(np.uint8).tobytes()
def unpack4(b, n): b = np.frombuffer(b, np.uint8).astype(np.int64); q = np.stack([b & 15, b >> 4], 1).ravel()[:n]; return np.where(q > 7, q - 16, q)
def decode4_many(Q, A, I):
    """decode4 for many pieces at once (same numbers, faster)"""
    N = len(Q); L = np.array([len(q) for q in Q]); od = np.argsort(-L); n = L.max(); C = np.zeros((n, N), np.int64); A = np.asarray(A, np.int64)[od]; idx = np.asarray(I, np.int64)[od].copy(); y = np.zeros((n + ORDER, N), np.int64)
    for c, i in enumerate(od): C[:L[i], c] = Q[i]
    L = L[od]; m = N
    for t in range(n):
        while m and L[m - 1] <= t: m -= 1
        s = 2048 + sum(A[:m, k] * y[t + ORDER - 1 - k, :m] for k in range(ORDER)); assert np.abs(s).max() < 2 ** 31; o = 2 * C[t, :m] + 1
        y[t + ORDER, :m] = np.clip((s >> 12) + ((o * STEP[idx[:m]]) >> 4), -32768, 32767); idx[:m] = np.clip(idx[:m] + MOVE[np.abs(o) >> 1], 0, 255)
    out = [None] * N
    for c, i in enumerate(od): out[i] = y[ORDER:ORDER + L[c], c].copy()
    return out
