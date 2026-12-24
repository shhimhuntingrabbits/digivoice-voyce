"""Constants of the load test singer, version 2 (2026-12-20), used by the chip code (vs_gen.py) and its reference (vs_ref.py). float32 bit patterns.
Version 1: singtest_v1_261220/. Inside, the singers run at 24 kHz (the recordings hold nothing above 12 kHz), so periods are in 24 kHz samples."""
import math, struct
h = lambda x: "0x%08X" % struct.unpack("<I", struct.pack("<f", x))[0]            # noqa: E731
BLK, NG, HIST, LIMIT = 16, 4, 7, 1.5                      # samples a frame; grains a singer; samples kept for the doubling filter; half a grain, in periods at most
LO, HI = 24 * 256, 88 * 256                               # note words outside this are held at the edge (a choir sings 36..84)
HOLD = 150                                                # frames a singer taken off the note may ring on (a grain at note 24 lasts 138)
FIR = (0.6210162, -0.1677318, 0.063269, -0.0165533)      # the point between two samples, from the four on each side: least squares over 0..8.8 kHz, flat within 0.4 dB to 9 kHz
K = {"C0": "0x3F800000", "C1": "0x3F317279", "C2": "0x3E75EB17", "C3": "0x3D64A72C", "C4": "0x3C1355D8", "C5": "0x3AF5EC29", "N69": "0xC0B80000", "N12": "0x39AAAAAB",
     "LT": h(math.log2(24000 / 440)), "HALF": "0x3F000000", "ONE": "0x3F800000", "MONE": "0xBF800000", "SZ": "0x37A3D70A", "SZ0": "0x3EA3D70A", "LIM": h(LIMIT), "LIMI": h(1 / LIMIT),
     "PI": "0x40490FDB", "TW": "0x3DAAAAAB", "ATT": "0x3DAACD9F", "REL": "0x3F666666", "RELS": "0x3B03126F", "BLK": h(float(BLK)), "S64": "0x42800000", "SB": h(1 / BLK),
     "NSM": h(.125), "RES": h(.95), "TINY": h(1e-12), "TWO": h(2.), "MLT": h(2.),
     "F0": h(FIR[0]), "F1": h(FIR[1]), "F2": h(FIR[2]), "F3": h(FIR[3])}
