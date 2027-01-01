"""Logical-pixel artwork for the primary bar. No timers or device queries."""
import math

import cairo

from glass import BLUE, ICE, SOFT, TEXT, rounded, text
from levels import icon
from music import stamp

WIDTH, HEIGHT, TOP = 360, 184, 2
SIZES = {
    'clock': (192, 32), 'mini': (212, 32), 'player': (332, 168),
    'volume': (276, 32), 'brightness': (276, 32),
    'bluetooth': (286, 70), 'battery': (286, 70), 'notification': (286, 70),
}
BUTTONS = (104, 166, 228)
TRACK = (56, 276)


def shell(cr, w, h):
    """Only the top strip has to cover the fallback Polybar date."""
    x = (WIDTH-w)/2
    radius = min(h/2, 24)
    if h > 32:
        for i in (6, 4, 2):
            rounded(cr, x-i, TOP+3, w+2*i, h+i, radius+i)
            cr.set_source_rgba(.01, .035, .08, min(1, (h-32)/32)*.065)
            cr.fill()
    rounded(cr, x+.5, TOP+.5, w-1, h-1, radius)
    bg = cairo.LinearGradient(0, TOP, 0, TOP+h)
    bg.add_color_stop_rgb(0, .088, .15, .228)
    bg.add_color_stop_rgb(min(1, 33/h), .042, .084, .147)
    if h > 33:
        bg.add_color_stop_rgba(1, .061, .108, .175, .96)
    cr.set_source(bg)
    cr.fill_preserve()
    cr.set_line_width(1)
    cr.set_source_rgba(*ICE[:3], .36)
    cr.stroke_preserve()
    cr.clip()


def waveform(cr, x, y, values):
    for i, height in enumerate(values):
        rounded(cr, x+5*i, y-height/2, 3, height, 1.5)
    cr.set_source_rgba(*ICE)
    cr.fill()


def player(cr, island):
    media = island.music
    _, top, _, bottom = cr.clip_extents()
    if top < 74:
        media.artwork(cr, 19, 15, 56, 13)
        title, subtitle = media.titles()
        text(cr, title, 89, 30, 16, width=176, bold=True)
        text(cr, subtitle, 89, 55, 12, SOFT, width=176)
        waveform(cr, 278, 42, island.bars)
    if bottom > 111:
        for i, x in enumerate(BUTTONS):
            media.button(cr, i, x, 133, island.highlight)
    if bottom < 76 or top > 107:
        return
    length = media.length
    pos = media.position() if island.seek is None else island.seek
    text(cr, stamp(pos) if length else '--:--', 13, 91, 11, SOFT, font='JetBrains Mono')
    text(cr, stamp(length) if length else '--:--', 319, 91, 11, SOFT,
         align='right', font='JetBrains Mono')
    a, b = TRACK
    rounded(cr, a, 89, b-a, 4, 2)
    cr.set_source_rgba(*SOFT[:3], .23)
    cr.fill()
    if length:
        end = a+(b-a)*min(1, pos/length)
        cr.set_source_rgba(*ICE)
        rounded(cr, a, 89, end-a, 4, 2)
        cr.fill()
        if media.enabled(3):
            cr.arc(end, 91, 5 if island.highlight == 3 else 3, 0, math.tau)
            cr.fill()


def level(cr, kind, value, amount):
    left, _, right, _ = cr.clip_extents()
    if left < 40:
        cr.save()
        cr.translate(-3, -10)
        icon(cr, kind)
        cr.restore()
    rounded(cr, 47, 13, 157, 6, 3)
    cr.set_source_rgba(*SOFT[:3], .25)
    cr.fill()
    if amount > 0:
        fill = cairo.LinearGradient(47, 0, 204, 0)
        fill.add_color_stop_rgba(0, *BLUE)
        fill.add_color_stop_rgba(1, *ICE)
        cr.set_source(fill)
        rounded(cr, 47, 13, 157*amount/100, 6, 3)
        cr.fill()
    if right > 208:
        label = '静音' if kind == 'muted' else f'{value}%'
        text(cr, label, 259, 16, 14, align='right', bold=True, font='JetBrains Mono')


def notice(cr, message):
    kind, title, detail = message
    rounded(cr, 16, 15, 40, 40, 13)
    cr.set_source_rgba(*BLUE[:3], .26)
    cr.fill()
    symbol = {'bluetooth': '', 'battery': '', 'notification': ''}[kind]
    text(cr, symbol, 36, 35, 19, ICE, align='center', font='FontAwesome')
    text(cr, title, 70, 23, 15, width=198, bold=True)
    text(cr, detail, 70, 47, 12, SOFT, width=198)


def content(cr, island, mode, opacity, payload, amount):
    if opacity <= 0:
        return
    cr.save()
    w, h = SIZES[mode]
    cr.translate((WIDTH-w)/2, TOP)
    if opacity < 1:
        cr.push_group()
    if mode == 'clock':
        text(cr, island.date, 18, 16, 13, SOFT, width=94)
        cr.arc(111, 16, 2, 0, math.tau)
        cr.set_source_rgba(*ICE)
        cr.fill()
        text(cr, island.time, w-17, 16, 15, bold=True, align='right', font='JetBrains Mono')
    elif mode == 'mini':
        island.music.artwork(cr, 8, 4, 24, 7)
        waveform(cr, 45, 16, island.bars)
        text(cr, island.time, w-17, 16, 15, bold=True, align='right', font='JetBrains Mono')
        text(cr, island.day, 110, 16, 12, SOFT, align='center')
    elif mode == 'player':
        player(cr, island)
    elif mode in ('volume', 'brightness'):
        level(cr, *payload, amount)
    else:
        notice(cr, payload)
    if opacity < 1:
        cr.pop_group_to_source()
        cr.paint_with_alpha(opacity)
    cr.restore()
