# Voices and knobs

This describes Voyce as built for OS 1.11 on 2026-12-22.

## Voices

| On screen | Voice | Singers a note | Syllables |
|---|---|---|---|
| CLASC | Classic: a steady, synthetic voice | 1 | AH OOH OH EH EE YAH WAH WEE WOW MAH MEE MOO LA NO DOO BA |
| SCAT | Scat, a man | 1 | BAP DAP BOP BOOP DOOT DOOWAH BA DA DOO BOO BEE DEE DAY DOH DWEE DWAH YAH WAH WEE WOW HEY LA NO MEE AH OOH SHOO SKEE |
| SCATF | Scat F, a woman | 1 | The same 28 as Scat |
| BASS | Bass, a low man | 1 | DOOM BOM DOOT BOP DOO DOH BOO BOH OH OOH BAH DAH MOH |
| CHOIR | Choir | up to 8 | AH OOH OH EH EE MAH MOO MEE MOH LA LOO LEE NO NOO WAH DOO |
| BIG | Big Choir | up to 20 | The same 16 as Choir |

The choirs are built from eight recorded singers, four men and four women. At most 90 singers sing at once, so a note in a big chord gets fewer singers.

Words that end in T, P or M close when you let the key go, so the length of the note decides when the ending comes.

## Knobs

Each knob runs from 0 to 127, except VOICE and SYL, which show names.

| Page | Top row | Bottom row |
|---|---|---|
| 1 | VOICE, SYL, SIZE, TONE | RAND, CONS, VOWL, PTCH |
| 2 | ATK, GLID, TAIL, SPRD | SING, RATE, SCOP, VELO |
| 3 | VIB, VRAT, VDLY, DRFT | STRK, OPEN, GRWL, ROBO |

### Page 1: who sings, and what

| Knob | What it does | Starts at |
|---|---|---|
| **VOICE** | Picks the voice. It does not change the other knobs | SCAT |
| **SYL** | Picks the syllable, from the voice's own list | BAP |
| **SIZE** | Size of the mouth: left is smaller and brighter, right is bigger and deeper | 64 |
| **TONE** | Left is darker, right is brighter | 64 |
| **RAND** | Each note picks a syllable at random, from SYL up to this many names further on | 0 |
| **CONS** | How loud the consonants are, 16 dB either way | 64 |
| **VOWL** | Leans the vowel towards EE (left) or OO (right) | 64 |
| **PTCH** | Tuning, 12 semitones either way. Aim an LFO here to move the pitch | 64 |

### Page 2: how a note moves

| Knob | What it does | Starts at |
|---|---|---|
| **ATK** | Fade-in, up to about 1 second | 0 |
| **GLID** | How fast the mouth moves inside a syllable such as WAH. For slides between notes, use the Digitone's portamento | 64 |
| **TAIL** | Fade-out after the key comes up, up to 2.7 seconds | 76 |
| **SPRD** | How far apart the choir singers are in pitch and time. Choirs only | 64 |
| **SING** | How many of the choir sing: 0 is one singer, 127 is all of them. Choirs only | 127 |
| **RATE** | Speed of the consonants, from half to double | 64 |
| **SCOP** | The note starts low and slides up, by as much as 7 semitones | 64 |
| **VELO** | How much key velocity changes the loudness | 64 |

### Page 3: colour and movement

| Knob | What it does | Starts at |
|---|---|---|
| **VIB** | Vibrato depth | 0 |
| **VRAT** | Vibrato speed, about 3 to 9 swings a second | 64 |
| **VDLY** | How long before the vibrato begins, up to 1.6 seconds | 36 |
| **DRFT** | Slow wandering of the pitch | 64 |
| **STRK** | The mouth follows the note: bigger on low notes, smaller on high ones | 0 |
| **OPEN** | Each note opens from OO to its own vowel | 0 |
| **GRWL** | Growl, with an octave below rumbling along | 0 |
| **ROBO** | Steady pitch and a frozen mouth | 0 |

VOICE, SYL, RAND, SING and RATE are read when a note starts. Play the note again after turning them.

## Good to know

- **The first seconds after switching on are silent.** Voyce has to send its sounds to the sound chip first, which takes about 15 seconds. Other machines play straight away.
- **Voyce sets two AMP knobs when you pick it:** REL to 100 and SUS to 127. At the stock REL of 24, the Digitone fades the note so fast that closing consonants and TAIL are lost.
- **A vowel comes a little after the key**, up to about 60 ms with RATE in the middle, because the consonant has to be sung first.
- **Very low Bass notes sound gritty** below about note 33. The recordings the Bass is made from were sung higher, and the gaps between pulses become audible.
