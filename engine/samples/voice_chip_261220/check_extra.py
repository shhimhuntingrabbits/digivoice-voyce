"""Do the try-out knobs of vc_extra.py do what they say, and is the sound unchanged with all of them at rest?      python -B check_extra.py BANK_FOLDER      Our own code (AGPL-3.0-or-later)."""
import sys, pathlib
sys.dont_write_bytecode = True; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import numpy as np, vc_extra as E, vc_ref as R
F = sys.argv[1]; T = E.tables(F); SR = 48000
def go(sc, sec, X): return E.synth(F, sc, sec, X)
def f0(y, lo, hi, w=2400, h=480):
    o = []
    for a in range(0, len(y) - 2 * w, h): z = y[a:a + 2 * w] - y[a:a + 2 * w].mean(); S = np.fft.irfft(np.abs(np.fft.rfft(z * np.hanning(2 * w), 4 * w)) ** 2); L = np.arange(int(SR / hi), int(SR / lo)); i = L[np.argmax(S[L])]; p = (S[i - 1] - S[i + 1]) / (2 * (S[i - 1] - 2 * S[i] + S[i + 1])); o.append(SR / (i + p))
    return np.array(o)
J = E.jobs(); same = []
for n, X in J.items():
    sc, sec, _ = X[0]; a = R.Synth(T).run(R.play(sc, sec)); b = go(sc, sec, {})[1]; same.append(np.array_equal(a, b))
print("all at rest: same samples as vc_ref in", sum(same), "of", len(same), "scenes")
V = [(.1, "SCAT", "AH", 57, 2.3, dict(VIB=90))]
for k, X in (("VRAT", dict(VRAT=.6, VDLY=0)), ("VRAT", dict(VRAT=1., VDLY=0)), ("VRAT", dict(VRAT=1.6, VDLY=0))): c = 1200 * np.log2(f0(go(V, 2.7, X)[1][int(.6 * SR):int(2.3 * SR)], 180, 270) / 220); c -= c.mean(); Z = np.abs(np.fft.rfft(c * np.hanning(len(c)), 4096)); print(k, X["VRAT"], "vibrato measured %.1f a second" % (np.argmax(Z[60:]) + 60 and (np.argmax(Z[60:]) + 60) * 100 / 4096))
for d in (0, 450, 1200): c = 1200 * np.log2(f0(go(V, 2.7, dict(VDLY=d))[1][int(.2 * SR):int(2.3 * SR)], 180, 270) / 220); w = np.array([np.ptp(c[i:i + 22]) for i in range(len(c) - 22)]); print("VDLY", d, "swing over 45 cents from %.2f s" % (np.argmax(w > 45) / 100 + .2))
for r in (.5, 1., 2.): s, y = go([(.1, "SCAT", "NO", 55, .6, {})], 1.2, dict(RATE=r)); q = [g for g in s.G]; print("RATE", r, "vowel comes %.0f ms after the key" % (float(s.N[0].lead) / 24))
def cen(y): Z = np.abs(np.fft.rfft(y * np.hanning(len(y)))) ** 2; f = np.fft.rfftfreq(len(y), 1 / SR); m = (f > 200) & (f < 3500); return (Z[m] * f[m]).sum() / Z[m].sum()
for n in (43, 55, 67): a, b = (cen(go([(.1, "SCAT", "AH", n, .8, {})], 1., dict(STRK=k))[1][int(.3 * SR):int(.8 * SR)]) for k in (0, 1.)); print("STRK note", n, "centre of the sound %.0f -> %.0f Hz" % (a, b))
for k in (0, .4, 1.): y = go(E.jobs()["OPEN_off_half_full_choir"][0][0], 2.2, dict(OPEN=k))[1]; print("OPEN", k, "centre of the sound at 0.15, 0.3, 0.5, 0.9 s:", [round(cen(y[int(t * SR):int((t + .08) * SR)])) for t in (.15, .3, .5, .9)], "Hz")
for k in (0, .5, 1.): y = go([(.1, "SCAT", "AH", 55, .9, {})], 1., dict(GRWL=k))[1][int(.3 * SR):int(.9 * SR)]; Z = np.abs(np.fft.rfft(y * np.hanning(len(y)), 1 << 17)); b = lambda f: Z[int((f - 6) * (1 << 17) / SR):int((f + 6) * (1 << 17) / SR)].max(); h = 196.; print("GRWL", k, "octave-lower tones against the voice's own: %.0f dB" % (20 * np.log10(sum(b(h * (i + .5)) for i in range(6)) / sum(b(h * (i + 1)) for i in range(6)))))
