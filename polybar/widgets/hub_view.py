"""Single translucent pane, with independently animated content layers."""
from functools import lru_cache
import math

import cairo

from glass import Gdk, ICE, SOFT, TEXT, rounded, text
import hub_wall_view as gallery
from hub_motion import METERS
from layout import Box
from levels import icon as level_icon

WIDTH, HEIGHT = 520, 504
ROWS, STEP = 6, 56
INK = (.055, .16, .26, 1)
ACCENT = ICE
RAISED = (.83, .91, 1, .12)
ACTIONS = ('wifi', 'bluetooth', 'quiet', 'awake')
RADIOS = {'wifi': 'Wi-Fi', 'bluetooth': '蓝牙'}
TITLES = {**RADIOS, 'quiet': '勿扰', 'awake': '保持唤醒', 'notes': '通知中心'}
ICONS = dict(search='', screen='', audio='', muted='', brightness='', wifi='',
             bluetooth='', quiet='', awake='', bell='', notes='', back='',
             next='', check='', terminal='', folder='', code='', globe='',
             settings='', app='', walls='')
FRAME = Box(16, 36, 488, 432)
HINT = Box(42, 473, 436, 30)
TRACK = (48, 318)
NAV = {'search': '搜索', 'notes': '通知', 'walls': '壁纸', 'screen': ''}
BUTTONS = {key: Box(298+100*(i % 2), 68+95*(i//2), 56, 56) for i, key in enumerate(ACTIONS)}
HOME = dict(clock=Box(46, 64, 202, 202), actions=Box(276, 64, 200, 204),
            audio=Box(44, 280, 432, 46), brightness=Box(44, 328, 432, 46),
            nav=Box(40, 391, 440, 68))
POWER = Box(398, 59, 84, 36)


def layout(page):
    if page == 'home':
        return HOME
    if page == 'clock':
        return dict(clock=Box(84, 76, 352, 352))
    if page == 'walls':
        return gallery.CARDS
    return dict(back=Box(31, 52, 50, 50), title=Box(81, 52, 408, 50),
                results=Box(27, 103, 466, 352))


def inside(box, x, y, r):
    """Distance to the inner rectangle of the same rounded path we paint."""
    dx = max(box.x+r-x, x-box.x-box.w+r, 0)
    dy = max(box.y+r-y, y-box.y-box.h+r, 0)
    return dx*dx + dy*dy <= r*r


def hit(cards, x, y, page):
    if not inside(gallery.FRAME if page == 'walls' else FRAME, x, y, 34):
        return ''
    for key, box in cards.items():
        if not box.contains(x, y):
            continue
        if key == 'actions':
            return next((name for name, b in BUTTONS.items() if inside(b, x, y, 28)), 'panel')
        if key == 'nav':
            return tuple(NAV)[int((x-box.x)//(box.w/4))]
        if key == 'title' and page in RADIOS and inside(POWER, x, y, 18):
            return page + '-power'
        if key == 'results':
            row = int((y-box.y-8)//STEP)
            return f'row{row}' if 0 <= row < ROWS else 'list'
        if key in ('apply', 'clock', 'previous', 'next') and not inside(box, x, y, box.h/2):
            return 'panel'
        return key
    return 'panel'


def fill(cr, box, radius, color):
    rounded(cr, *box, radius)
    cr.set_source_rgba(*color)
    cr.fill()


def symbol(cr, name, x, y, size=19, color=ICE):
    text(cr, ICONS.get(name, ICONS['app']), x, y, size, color, align='center', font='FontAwesome')


def badge(cr, label, x, y):
    w = max(22, len(label)*8+10)
    fill(cr, Box(x-w/2, y-11, w, 22), 7, RAISED)
    text(cr, label, x, y, 12, SOFT, align='center', bold=True, font='JetBrains Mono')


def line_icon(cr, name, x, y, size, color):
    """Draw the same lightweight 24-unit glyphs on both physical displays."""
    cr.save()
    cr.new_path()
    cr.translate(x, y)
    cr.scale(size/24, size/24)
    cr.translate(-12, -12)
    cr.set_source_rgba(*color)
    cr.set_line_width(1.8)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)

    def path(*points):
        cr.move_to(*points[0])
        for point in points[1:]:
            cr.line_to(*point)

    if name == 'wifi':
        for radius in (15, 10, 5):
            cr.new_sub_path()
            cr.arc(12, 20, radius, -2.33, -.81)
        path((11.6, 20), (12.4, 20))
    elif name == 'bluetooth':
        path((6, 6), (18, 18), (12, 22), (12, 2), (18, 6), (6, 18))
    elif name == 'quiet':
        cr.move_to(21, 14)
        cr.curve_to(16, 16, 8, 10, 10, 3)
        cr.curve_to(-2, 6, 3, 25, 16, 21)
        cr.curve_to(19, 20, 21, 17, 21, 14)
    elif name == 'awake':
        path((3, 9), (17, 9), (17, 15))
        cr.curve_to(17, 23, 3, 23, 3, 15)
        cr.close_path()
        cr.move_to(17, 10)
        cr.curve_to(24, 9, 24, 17, 17, 16)
        for i in (6, 10, 14):
            path((i, 3), (i, 5))
    elif name == 'search':
        cr.arc(10, 10, 7, 0, math.tau)
        path((15, 15), (21, 21))
    elif name == 'screen':
        rounded(cr, 2, 4, 20, 13, 2)
        path((12, 17), (12, 21))
        path((8, 21), (16, 21))
    elif name == 'notes':
        cr.arc(12, 10, 7, math.pi, math.tau)
        cr.curve_to(19, 14, 20, 15, 21, 17)
        cr.line_to(3, 17)
        cr.curve_to(4, 15, 5, 14, 5, 10)
        cr.move_to(10, 20)
        cr.curve_to(11, 22, 13, 22, 14, 20)
    elif name == 'walls':
        rounded(cr, 3, 3, 18, 18, 2)
        path((3, 17), (8, 12), (11, 15), (16, 10), (21, 15))
        cr.new_sub_path()
        cr.arc(8, 8, 1, 0, math.tau)
    cr.stroke()
    cr.restore()


def clock_origin(cr, w):
    # Reserve one line below the dial so the hands never cover the date.
    cr.scale(w/202, w/202)
    cr.translate(101, 89)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)


def clock(cr, w, now):
    clock_origin(cr, w)
    cr.save()
    for i in range(60):
        major = i % 5 == 0
        cr.set_source_rgba(*SOFT[:3], .94 if major else .48)
        cr.set_line_width(2.4 if major else 1.35)
        cr.move_to(0, -86)
        cr.line_to(0, -77 if major else -82)
        cr.stroke()
        cr.rotate(math.tau/60)
    cr.restore()
    for i in range(12):
        angle = math.tau*i/12
        text(cr, str(i or 12), 65*math.sin(angle), -65*math.cos(angle), 15, TEXT,
             align='center', font='Comfortaa', bold=True)
    day = '周'+'一二三四五六日'[now.weekday()]
    text(cr, now.strftime('%H:%M'), -55, 104, 15, TEXT, align='center', font='Comfortaa', bold=True)
    text(cr, f'{day}  {now.month} 月 {now.day} 日', 29, 103, 13, SOFT, align='center')


def hand_angles(now):
    """Clockwise radians from twelve, including elapsed minutes and seconds."""
    minutes = now.minute + now.second/60
    hours = now.hour % 12 + minutes/60
    return math.tau*hours/12, math.tau*minutes/60, math.tau*now.second/60


def hands(cr, w, now, opacity):
    clock_origin(cr, w)
    hour, minute, second = hand_angles(now)
    for angle, length, tail, width, color in ((hour, 40, 0, 5.4, TEXT),
                                              (minute, 54, 0, 3.4, TEXT),
                                              (second, 81, 15, 1.6, ACCENT)):
        cr.save()
        cr.rotate(angle)
        cr.move_to(0, tail)
        cr.line_to(0, -length)
        cr.set_line_width(width+1.6)
        cr.set_source_rgba(*INK[:3], .62*opacity)
        cr.stroke_preserve()
        cr.set_line_width(width)
        cr.set_source_rgba(*color[:3], opacity)
        cr.stroke()
        cr.restore()
    for radius, color in ((3.8, ACCENT), (1.5, INK)):
        cr.arc(0, 0, radius, 0, math.tau)
        cr.set_source_rgba(*color[:3], opacity)
        cr.fill()


def meter(cr, key, values, level, w, h):
    muted = key == 'audio' and values['muted']
    value = values[key]
    minimum = 40 if key == 'brightness' else 0
    ratio = min(1, max(0, (level-minimum)/(100-minimum)))
    x, length = TRACK
    y = h/2
    cr.save()
    cr.translate(-15, y-26)
    level_icon(cr, 'muted' if muted else key)
    cr.restore()
    fill(cr, Box(x, y-4, length, 8), 4, (.9, .95, 1, .18))
    if value is not None:
        if ratio > 0:
            fill(cr, Box(x, y-4, ratio*length, 8), 4, SOFT if muted else ACCENT)
        knob = x+length*ratio
        fill(cr, Box(knob-11, y-9, 22, 22), 11, (.03, .09, .16, .19))
        fill(cr, Box(knob-9, y-9, 18, 18), 9, TEXT)
    label = '静音' if muted else f'{value}%' if value is not None else '–'
    text(cr, label, w-2, y, 15, TEXT, align='right')


def results(cr, hub, w, h):
    rows = hub.lists.items
    if not rows:
        text(cr, hub.lists.message, w/2, h/2, 15, SOFT, align='center')
        return
    for i, row in enumerate(rows[hub.first:hub.first+ROWS]):
        y = 8+STEP*(i+.5)
        active = i+hub.first == hub.cursor
        if active or hub.hover == f'row{i}':
            fill(cr, Box(9, y-26, w-18, 52), 16, (*ACCENT[:3], .23) if active else RAISED)
        symbol(cr, row.icon, 37, y, 18)
        text(cr, row.title[:240], 65, y-9 if row.detail else y, 15, TEXT, w-132, True)
        if row.detail:
            text(cr, row.detail[:300], 65, y+11, 12, SOFT, w-132)
        if row.active:
            symbol(cr, 'check', w-37, y, 15)
        elif active and hub.page == 'search':
            text(cr, '↵', w-37, y, 18, SOFT, align='center')
    if len(rows) > ROWS:
        size = max(20, (h-42)*ROWS/len(rows))
        y = 21 + (h-42-size)*hub.first/(len(rows)-ROWS)
        fill(cr, Box(w-6, y, 2, size), 1, ICE)


def content(cr, hub, key, w, h):
    values, walls = hub.controls.values, hub.walls
    if key == 'clock':
        clock(cr, w, hub.clock_time)
    elif key in METERS:
        meter(cr, key, values, hub.level(key), w, h)
    elif key == 'actions':
        for name, button in BUTTONS.items():
            cx = button.center[0] - HOME[key].x
            cy = button.center[1] - HOME[key].y
            disk = Box(cx-28, cy-28, 56, 56)
            enabled = values[name]
            fill(cr, disk, 28, ACCENT if enabled else RAISED)
            if hub.hover == name:
                fill(cr, disk, 28, (1, 1, 1, .15))
            line_icon(cr, name, cx, cy, 26, INK if enabled else TEXT if enabled is False else SOFT)
            text(cr, TITLES[name], cx, cy+45, 14, TEXT, align='center')
    elif key == 'nav':
        fill(cr, Box(4, 0, w-8, 1), .5, (.7, .85, 1, .21))
        for i, (action, name) in enumerate(NAV.items()):
            x, y = (i+.5)*w/4, 36
            if action == hub.hover:
                fill(cr, Box(x-54, y-24, 108, 48), 16, RAISED)
            left = x - (41 if action == 'screen' else 28)
            line_icon(cr, action, left, y, 20, TEXT)
            if action == 'notes' and hub.lists.items:
                fill(cr, Box(left+5, y-11, 7, 7), 4, ACCENT)
            text(cr, name or hub.screen_label, left+18, y, 14, TEXT, 76)
    elif key == 'back':
        symbol(cr, 'back', 25, 25, 25, TEXT)
    elif key == 'title':
        if hub.page == 'search':
            fill(cr, Box(0, 0, w, h), 21, RAISED)
            line_icon(cr, 'search', 25, 25, 20, TEXT)
            label = hub.keyboard.text
            text(cr, label[-30:] or '搜索应用', 49, 25, 16, TEXT if label else SOFT, w-116)
            if not label:
                fill(cr, Box(45, 15, 2, 20), 1, ICE)
            badge(cr, str(len(hub.lists.items)), w-34, 25)
        else:
            line_icon(cr, hub.page, 22, 25, 22, ACCENT)
            text(cr, TITLES[hub.page], 45, 25, 17, bold=True)
            if hub.page == 'notes':
                badge(cr, str(len(hub.lists.items)), w-36, 25)
            else:
                state = values[hub.page]
                title = hub.cards['title']
                b = Box(POWER.x-title.x, POWER.y-title.y, POWER.w, POWER.h)
                fill(cr, b, 18, ACCENT if state else RAISED)
                text(cr, '已开启' if state else '已关闭' if state is False else '不可用',
                     *b.center, 13, INK if state else SOFT, align='center', bold=True)
    elif key in ('previous', 'next'):
        fill(cr, Box(0, 0, w, h), w/2, (*ACCENT[:3], .32) if hub.hover == key else RAISED)
        symbol(cr, 'back' if key == 'previous' else 'next', w/2, h/2, 24, TEXT)
    elif key == 'name':
        label = walls.items[walls.index].stem[:160] if walls.items else '正在加载…'
        text(cr, hub.toast or label, w/2, h/2, 17, TEXT, w-175, align='center', bold=True)
        if walls.items:
            text(cr, f'{walls.index+1:02d} / {len(walls.items):02d}', w-2, h/2, 12,
                 SOFT, align='right', font='JetBrains Mono')
    elif key == 'apply':
        ready = walls.preview is not None and not walls.applying and not hub.preview.settled
        if ready:
            fill(cr, Box(0, 0, w, h), 25, ACCENT)
        label = ('已应用' if hub.preview.settled else '应用中…' if walls.applying else '应用  ↵' if ready else
                 '无法预览' if walls.failed else '加载中…')
        text(cr, label, w/2, h/2, 15,
             INK if ready else SOFT, align='center', bold=True)
    elif key == 'results':
        results(cr, hub, w, h)


def shape(frame, hint, area, scale):
    # Keep the blur mask fixed during a transition. X11 shape changes otherwise
    # force the compositor to re-query window geometry and release the pixmap.
    mask = cairo.ImageSurface(cairo.FORMAT_A1, area.w, area.h)
    cr = cairo.Context(mask)
    cr.scale(scale, scale)
    rounded(cr, *frame, 34)
    if hint:
        rounded(cr, *HINT, 15)
    cr.fill()
    return Gdk.cairo_region_create_from_surface(mask)


def glass(cr, box, alpha):
    bg = cairo.LinearGradient(box.x, box.y, box.x+box.w*.65, box.y+box.h)
    bg.add_color_stop_rgba(0, .16, .235, .36, alpha*.69)
    bg.add_color_stop_rgba(.53, .072, .137, .235, alpha*.63)
    bg.add_color_stop_rgba(1, .042, .087, .17, alpha*.68)
    rounded(cr, box.x+.5, box.y+.5, box.w-1, box.h-1, 34)
    cr.set_source(bg)
    cr.fill_preserve()
    cr.set_source_rgba(.82, .92, 1, .37*alpha)
    cr.set_line_width(1)
    cr.stroke()


@lru_cache(maxsize=2)
def pane(scale, box=FRAME):
    # Only the translucent tint and rim are static. Lumen still blurs the live
    # desktop underneath. Rasterizing once also keeps Cairo's gradient rounding
    # independent of the clip when only a small part of the pane changes.
    width, height = (gallery.WIDTH, gallery.HEIGHT) if box == gallery.FRAME else (WIDTH, HEIGHT)
    image = cairo.ImageSurface(cairo.FORMAT_ARGB32, round(width*scale), round(height*scale))
    image.set_device_scale(scale, scale)
    glass(cairo.Context(image), box, 1)
    return image


def layer(hub, key):
    box = hub.cards[key]
    # Rasterize the dial at its enlarged size once. Only scale the cached
    # image during zoom, so even a fast reversal reuses the same 60 ticks.
    if key == 'clock':
        box = layout('clock')['clock']
    scale = hub.scale
    image = cairo.ImageSurface(cairo.FORMAT_ARGB32,
                               math.ceil(box.w*scale), math.ceil(box.h*scale))
    image.set_device_scale(scale, scale)
    content(cairo.Context(image), hub, key, box.w, box.h)
    return image, box.w, box.h


def paint(cr, hub, cards, opening):
    box = gallery.FRAME if hub.page == 'walls' else FRAME
    hint = hub.hint()
    signature = box, bool(hint), hub.scale
    if hub.shaped != signature:
        region = shape(box, hint, hub.box, hub.scale)
        hub.get_window().shape_combine_region(region, 0, 0)
        hub.shaped = signature
    if opening == 1:
        cr.set_source_surface(pane(hub.scale, box))
        cr.paint()
    else:
        glass(cr, box, opening)
    for key, (dst, opacity) in cards.items():
        if opacity < .01:
            continue
        if key == 'strip':
            # During motion reuse each thumbnail instead of reallocating a
            # panel-wide bitmap for every tick.
            cr.save()
            cr.translate(dst.x, dst.y)
            if opacity < 1:
                cr.rectangle(0, 0, dst.w, dst.h)
                cr.clip()
                cr.push_group()
            hub.strip.paint(cr, hub.walls)
            if opacity < 1:
                cr.pop_group_to_source()
                cr.paint_with_alpha(opacity)
            cr.restore()
            hub.dirty.discard(key)
            continue
        if key in hub.cards and (key not in hub.layers or key in hub.dirty):
            hub.layers[key] = layer(hub, key)
            hub.dirty.discard(key)
        if key not in hub.layers:
            continue
        image, w, h = hub.layers[key]
        cr.save()
        cr.translate(dst.x, dst.y)
        cr.scale(dst.w/w, dst.h/h)
        cr.set_source_surface(image)
        if key == 'clock' and dst.w < w:
            cr.get_source().set_filter(cairo.FILTER_BILINEAR)
        cr.paint_with_alpha(opacity)
        if key == 'clock':
            hands(cr, w, hub.clock_time, opacity)
        cr.restore()
    hint_box = HINT
    if hint and cr.clip_extents()[3] >= hint_box.y-1:
        fill(cr, hint_box, 15, (.045, .095, .175, .82))
        text(cr, hint[:240], *hint_box.center, 13, TEXT, hint_box.w-28, align='center')
