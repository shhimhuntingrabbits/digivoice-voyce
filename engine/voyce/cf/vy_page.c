/* Voyce's SYN page renderer and two value texts on the ColdFire (Digivoice stage 3, 2026-12-22).
 *
 * A copy of tools/vox_cf/csrc/vx_page.c (the first engine's), which is dnfw's csrc/waverider/page.c (angellinares/dn2_firmware_explore,
 * commit 3e0a73f931, AGPL-3.0-or-later) cut down; its header names the firmware routines and the layout. Changed: three pages, a voice's own syllable
 * list, PTCH in semitones with a tenth, a bar from the middle for the knobs that rest there. The texts and tables are vy_pages.py's (vy_page_gen.h).
 * See CREDITS.md. */
#include "vy_page_gen.h"
#include "ui/canvas.h"

typedef unsigned int u32;
typedef unsigned short u16;
typedef unsigned char u8;

#define GET_VALUE  ((int (*)(void *, u32, u8 *))0x4006538E)   /* (view, id, &flag) */
#define TEXT       ((void (*)(void *, u32, int, int, int, const char *, ...))0x4011545C)
#define PAGE_COUNT ((int (*)(void *))0x400173CA)
#define PAGE_DOTS  ((void (*)(void *, void *, int, int, int))0x4006598A)
#define SPRINTF    ((int (*)(char *, const char *, ...))VY_SPRINTF)
#define FONT       0x44507ED8u
#define CENTRED    2
#define FILL       ((void (*)(void *, int, int, int, int, int))0x40114954u)   /* -1 inverts */

#define COL0  22
#define COLW  25
#define BAR_HALF 10

static void *method(void *obj, int offset)
{
    return *(void **)(*(char **)obj + offset);
}

/* the dotted track with the value filled in, from the left or, for a knob that rests at 64, from the middle */
static void indicator(void *c, int cx, int y, int k, int v)
{
    int span = vy_most[k];
    int x0 = cx - BAR_HALF, x1 = cx + BAR_HALF, at, from;
    if (span <= 0)
        return;
    if (v > span) v = span;
    for (int x = x0; x <= x1; x += 2)
        canvas_px(c, x, y);
    at = x0 + v * (x1 - x0) / span;
    from = vy_mid[k] ? cx : x0;
    canvas_column(c, at, y, y + 1);
    for (int x = (from < at ? from : at); x <= (from < at ? at : from); x++)
        canvas_px(c, x, y + 1);
}

static int coarse(int v, int hi)
{
    int c = (v & 0xFFFF) >> 8;
    return c > hi ? hi : c;
}

/* PTCH: 64 is 0; twelve semitones each way. TEN = tenths of a semitone, rounded */
static int tenths(int v)
{
    int c = (((v & 0xFFFF) >> 8) - 64) * 15;
    return c < 0 ? -((4 - c) >> 3) : (c + 4) >> 3;
}

/* the value texts the header asks for: f(buffer, value) (vy_pages.py, vx_fmt) */
void vy_ptch_fmt(char *out, int v)
{
    int t = tenths(v), a = t < 0 ? -t : t;
    SPRINTF(out, "%s%d.%d", t < 0 ? "-" : "", a / 10, a % 10);
}

/* SYL's name in the active track's voice. The voice's word is read a byte at a time: a sound can sit at an odd address */
void vy_syl_fmt(char *out, int v)
{
    const u8 *kit = *(const u8 *const *)VY_KIT;
    int voice = kit[*(const u8 *)VY_ACTIVE_TRACK * VY_STRIDE + VY_VOICE_AT];
    if (voice >= VY_VOICES)
        voice = VY_VOICES - 1;
    SPRINTF(out, "%s", vy_syl[voice][coarse(v, vy_count[voice] - 1)]);
}

void vy_page_draw(void *view, void *canvas)
{
    int page = ((int (*)(void *))method(view, 132))(view), n;
    if (page < 0 || page >= VY_PAGES)
        page = 0;
    for (int i = 0; i < 8; i++) {
        int top = i < 4, k = page * 8 + i;
        int cx = COL0 + COLW * (i & 3) + COLW / 2;
        int label_y = top ? 46 : 1, value_y = top ? 36 : 11, bar_y = top ? 33 : 21;
        u8 flag = 0;
        int v = GET_VALUE(view, vy_ids[k], &flag);
        TEXT(canvas, FONT, cx, label_y, CENTRED, "%.5s", vy_labels[k]);
        switch (vy_kind[k]) {
        case VY_NAMES:
            TEXT(canvas, FONT, cx, value_y, CENTRED, "%.5s", vy_voices[coarse(v, VY_VOICES - 1)]);
            break;
        case VY_SYL: {
            u8 f2 = 0;
            int voice = coarse(GET_VALUE(view, VY_VOICE_ID, &f2), VY_VOICES - 1);
            TEXT(canvas, FONT, cx, value_y, CENTRED, "%.5s", vy_cell[voice][coarse(v, vy_count[voice] - 1)]);
            break;
        }
        case VY_PTCH: {
            int t = tenths(v), a = t < 0 ? -t : t;
            TEXT(canvas, FONT, cx, value_y, CENTRED, "%s%d.%d", t < 0 ? "-" : "", a / 10, a % 10);
            indicator(canvas, cx, bar_y, k, v & 0xFFFF);
            break;
        }
        default:
            TEXT(canvas, FONT, cx, value_y, CENTRED, "%d", (v & 0xFFFF) >> 8);
            indicator(canvas, cx, bar_y, k, v & 0xFFFF);
            break;
        }
        if (flag)     /* p-locked on the trig being held: the cell inverted, as stock shows it */
            FILL(canvas, cx - COLW / 2 + 1, top ? bar_y - 1 : label_y - 1,
                 cx + COLW / 2 - 1, top ? label_y + 7 : bar_y + 2, -1);
    }
    /* the stock grid's own tail: the level meter, then the page dots */
    ((void (*)(void *, void *, int))method(view, 184))(view, canvas, 0);
    n = PAGE_COUNT(view);
    if (n > 1)
        PAGE_DOTS(view, canvas, n, page, 7);
}
