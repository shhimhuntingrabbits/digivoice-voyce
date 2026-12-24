"""Plays notes for a listening round, so that both hands are free for the knobs (Voyce stage 4, 2026-12-22).

    python tools\\vox_hw\\vy_listen.py phrase --port U2MIDI     a short phrase around the voice's middle, again and again
    python tools\\vox_hw\\vy_listen.py steps  --port U2MIDI     nine notes from low to high, numbered on the screen, again and again
    python tools\\vox_hw\\vy_listen.py chord  --port U2MIDI     a four-note chord, again and again

Ctrl+C stops it; every note is let go. It stops by itself after --minutes (15). It only sends notes, on one channel
(--ch, 1 unless told otherwise). The MIDI port code is vox_notes.py's. Our own code (Digivoice, AGPL-3.0-or-later).
"""
import argparse
import sys
import time

import vox_notes

# (notes that start together, seconds held, seconds of rest)
PHRASE = [((50,), .25, .25), ((55,), .25, .25), ((57,), .25, .25), ((52,), .25, .25), ((50,), 1.6, .9)]
STEPS = [((n,), 1.1, .5) for n in (36, 40, 45, 50, 55, 60, 64, 69, 72)]
CHORD = [((48, 55, 60, 64), 2.5, 1.0)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["phrase", "steps", "chord"])
    ap.add_argument("--port", required=True, help="a part of the MIDI OUT port's name")
    ap.add_argument("--ch", type=int, default=1)
    ap.add_argument("--minutes", type=float, default=15.0)
    a = ap.parse_args()
    score = dict(phrase=PHRASE, steps=STEPS, chord=CHORD)[a.cmd]
    o = vox_notes.Out(a.port, a.ch)
    print(f"playing '{a.cmd}' on channel {a.ch} through {o.name}. Ctrl+C stops it.", flush=True)
    end = time.time() + 60 * a.minutes
    try:
        while time.time() < end:
            for i, (notes, held, rest) in enumerate(score, 1):
                if a.cmd == "steps":
                    print(f"  step {i} of {len(score)}", flush=True)
                o.on(notes)
                time.sleep(held)
                o.off(notes)
                time.sleep(rest)
            if a.cmd == "steps":
                print("  --- from the bottom again ---", flush=True)
                time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        o.off(range(128))
        o.msg(0xB0, 123, 0)
        o.close()
    print("stopped, all notes let go")
    return 0


if __name__ == "__main__":
    sys.exit(main())
