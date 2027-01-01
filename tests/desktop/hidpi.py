"""Xvfb only. Verify physical pixel sizes and pointer maps on mixed-DPI screens."""
from pathlib import Path
import os
import subprocess
import sys
from input import Gdk, root, click, combo, move, mod, out, until, wait, windows, prop, shape_rectangles
from gi.repository import GdkX11
assert os.environ['MONITOR'] == 'right' and root.get_width() == 5760
sys.path.insert(0, str(Path(os.environ['FIXTURE_REPO'])/'polybar/widgets'))
from bridge import Panel, bar_id, CLIENTS, NAMES
from spectrum import COLORS, BARS

p=Panel(bar_id('right'))
assert p.bounds==(1920,0,3840,60),p.bounds
assert p.frame(bar_id('left'))==(0,0,1920,40)
assert p.scale==1.5
print('PASS: actual Polybar heights 60 & 40, desktop',p.start,flush=True)

# Examine Polybar itself, underneath the island. All fallback text must fit
# between the rounded ends of the 192 x 32 clock, including on HiDPI.
primary_bar = GdkX11.X11Window.foreign_new_for_display(Gdk.Display.get_default(), p.bar)

def date_span():
    buf = Gdk.pixbuf_get_from_window(primary_bar, p.bounds.w//2-180, 0, 360, 54)
    data = buf.get_pixels()
    step = buf.get_n_channels()
    return [i % buf.get_rowstride() // step - 180 for i in range(0, len(data), step)
            if max(data[i:i+3]) > 100]

until(date_span, 4)
span = date_span()
assert min(span) >= -120 and max(span) < 120, (min(span), max(span))
print('PASS: fallback date stays clear of both clock corners', min(span), max(span))

def capture(name,x,y,w,h):
    # A full 5760x2160 software GLX frame may take longer than a popup animation.
    if name in ('launcher','calendar','music','preview') or name.startswith(('notification-', 'center-')):
        def painted():
            img=Gdk.pixbuf_get_from_window(root,x,y,w,h)
            data=img.get_pixels()
            row = 160 if name.startswith('center-') else max(0,90-y)
            return sum(v>185 for v in data[row*img.get_rowstride()::img.get_n_channels()])>65
        until(painted,6)
        wait(.4)
    buf=Gdk.pixbuf_get_from_window(root,x,y,w,h)
    buf.savev(str(out/(name+'.png')),'png',[],[])
    return buf

def hint(wid):
    return prop(wid,'WM_NORMAL_HINTS').split('base size: ')[-1].splitlines()[0]

def open_st(x):
    move(x,280)
    desktop = p.start if x >= 1920 else 0
    if p.first(1) != desktop:
        p.lib.panel_switch(desktop+1)
        until(lambda:p.first(1)==desktop+1,4)
        p.lib.panel_switch(desktop)
        until(lambda:p.first(1)==desktop,4)
        wait(.32)
    before={w[0] for w in windows('st')}
    subprocess.Popen(['st','-e','sleep','120'])
    until(lambda:len(windows('st'))>len(before),5)
    wid=next(w[0] for w in windows('st') if w[0] not in before)
    wait(.8)
    print('terminal',wid,p.frame(int(wid,16)),hint(wid),flush=True)
    return wid

def shown(cls):
    for w in windows(cls):
        if 'IsViewable' in subprocess.run(['xwininfo','-id',w[0]],capture_output=True,text=True).stdout:
            return w
    return None

# Both monitors keep exactly one empty number. These labels must not create
# previews or take clicks away from the adjacent meter.
def number(base):
    raw=p.prop(NAMES).decode().split('\0')
    return [v.strip(' \u200b') for v in raw[base:base+9]]

move(2260,280)
mod('4')
until(lambda:number(p.start)[3]=='4')
assert [s for s in number(p.start) if s]==['4']
assert [s for s in number(0) if s]==['1']
wait(.45)
mark=p.underline()
assert mark,mark
move(1920+sum(mark)//2,20,.5)
assert not shown('LumenWorkspace')
capture('empty-main',1920,0,440,60)
capture('empty-left',0,0,250,40)
move(340,200,.3)
until(lambda:p.first(1)==0)
until(lambda: shown('LumenSelection') and shown('LumenSelection')[3:] == (0,0,960,36))
move(2280,200,.3)
until(lambda:p.first(1)==p.start+3)
until(lambda: shown('LumenSelection') and shown('LumenSelection')[3:] == (1920,0,1920,54))
mod('b')
until(lambda: not shown('LumenSelection'))
mod('b')
until(lambda: shown('LumenSelection'))
print('PASS: workspace highlight stays on the active bar and follows Alt+B')
mod('1')
until(lambda:p.first(1)==p.start)
print('PASS: per-monitor empty tag numbers, focus follows monitor, no empty preview')
left=open_st(360)
assert hint(left)=='16 by 16',hint(left)
one=open_st(2220)
two=open_st(2230)
assert hint(one)==hint(two)=='32 by 32',(hint(one),hint(two))
frames=p.visible(p.numbers(CLIENTS),True)
a,b=sorted(frames.values())
print('native 4K tiles',a,b,flush=True)
mod('a')
until(lambda:len(windows('DwmOverviewCard'))==2,5)
# One frame surrounds both windows of tag 1. Its stroke and label scale
# together, even if the other monitor has a different physical DPI.
def frame_box():
    frames=windows('DwmOverviewFrame')
    return frames[0][3:] if frames else None

until(lambda:frame_box() and frame_box()[0]>1920 and frame_box()[1]>60,5)
fx,fy,fw,fh=frame_box()
assert fx>=1920 and fx+fw<=5760 and 850<fw<1350, frame_box()

# The compositor should see four small islands, not the transparent center.
rects = shape_rectangles(windows('DwmOverviewFrame')[0][0])
area = sum(w*h for x,y,w,h in rects)
assert 0 < area < fw*fh*.15, (area, fw*fh)
assert {(x >= fw//2, y >= fh//2) for x,y,w,h in rects} == {
    (False, False), (False, True), (True, False), (True, True)}
print('PASS: 4K corner region',area,'of',fw*fh,'pixels')
for card in windows('DwmOverviewCard'):
    x,y,w,h=card[3:]
    assert fx<=x and x+w<=fx+fw and fy<=y and y+h<=fy+fh, card

def accent_count():
    buf=Gdk.pixbuf_get_from_window(root,fx,fy,105,100)
    data=buf.get_pixels()
    stride=buf.get_rowstride()
    return sum(max(abs(a-b) for a,b in zip(data[i:i+3],(133,204,255)))<10
               for row in range(0,100*stride,stride)
               for i in range(row,row+105*buf.get_n_channels(),buf.get_n_channels()))
try:
    until(lambda:accent_count()>100,8)
except AssertionError:
    capture("overview-corner",fx,fy,120,120)
    print("corner",frame_box(),accent_count(),flush=True)
    raise
# The frame is independent of the backdrop's fade-in. Wait for the label
# itself, not for a fixed number of software GLX frames.
def label_visible():
    strip=Gdk.pixbuf_get_from_window(root,fx+fw//2-192,fy+fh,384,86)
    return sum(v>180 for v in strip.get_pixels()[2::strip.get_n_channels()])>60
until(label_visible,8)
capture('overview-label',fx,fy+fh,fw,86)
combo('Right')
until(lambda: frame_box() and frame_box()[0] > fx+fw-30,4)
combo('period')
until(lambda: frame_box() and frame_box()[0]<1920 and len(windows('DwmOverviewCard'))==1,5)
assert frame_box()[2]<fw*.65
combo('Escape')
until(lambda:not windows('DwmOverviewCard'))
wait(.6)
print('PASS: 4K grouped windows, scaled corner accents, labels and independent overview monitors')
assert a.x==1928 and a.y==68 and b.x-a.x-a.w==8 and b.x+b.w==5752
assert 'Border width: 5' in subprocess.check_output(['xwininfo','-id',one],text=True)
print('PASS: 16/32px st, 5px 4K border and 8px gaps')
mod('p')
until(lambda:windows('dmenu'),5)
menu=windows('dmenu')[0]
assert menu[5]==1360 and menu[6] in (6*68,9*68),menu
wait(.6)
capture('launcher',menu[3]-10,menu[4]-10,menu[5]+20,menu[6]+20)
combo('Escape')
until(lambda:not windows('dmenu'))

# Use a private list, never launch a selected command. Read the backing window
# directly so the fading compositor image cannot satisfy an assertion.
launcher=subprocess.Popen(['dmenu','-i','-m','1','-l','2'], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True)
launcher.stdin.write('app-1\napp-2\napp-3\napp-4\n')
launcher.stdin.close()
until(lambda:shown('dmenu'),5)
wid,_,_,_,_,width,height=shown('dmenu')
surface=GdkX11.X11Window.foreign_new_for_display(Gdk.Display.get_default(),int(wid,16))

def selected_row(row):
    # Exactly one opaque blue accent must survive a partial redraw.
    strip=Gdk.pixbuf_get_from_window(surface,2,0,1,height)
    if not strip:
        return False
    data=strip.get_pixels()
    centers=[((2*r+1)*height//6)*strip.get_rowstride() for r in (1,2)]
    return [i for i,k in enumerate(centers) if data[k:k+3]==bytes.fromhex('0a84ff')]==[row]

until(lambda:selected_row(0))
combo('a')
combo('Down')
until(lambda:selected_row(1))
original=Gdk.pixbuf_get_from_window(surface,0,0,width,height).get_pixels()
combo('Up')
until(lambda:selected_row(0))
combo('Control_L','n')
until(lambda:selected_row(1))
assert Gdk.pixbuf_get_from_window(surface,0,0,width,height).get_pixels()==original
combo('Down')  # first row on the next page
until(lambda:selected_row(0))
combo('Up')
until(lambda:selected_row(1))
assert Gdk.pixbuf_get_from_window(surface,0,0,width,height).get_pixels()==original
combo('Return')
assert launcher.wait(timeout=3)==0 and launcher.stdout.read()=='app-2\n'
print('PASS: launcher selection, filtered rows and a full-page repaint match pixel for pixel')
wait(.6)
marker=p.underline()
assert marker,marker
bar=capture('meter',1920,0,800,60)
colors=[bytes.fromhex(c[1:]) for c in COLORS]
pixels=bar.get_pixels()
def is_blue(x,y):
    start=y*bar.get_rowstride()+x*bar.get_n_channels()
    return any(max(abs(a-b) for a,b in zip(pixels[start:start+3],c))<23 for c in colors)
groups=[]
for x in range(marker[1]+2,790):
    if any(is_blue(x,y) for y in range(3,53)):
        if not groups or x>groups[-1][-1]+1:
            groups.append([])
        groups[-1].append(x)
print('4K spectrum',len(groups),'widths',[len(g) for g in groups],flush=True)
assert len(groups)==BARS==20 and 4<=max(map(len,groups))<=6
assert groups[-1][0]-groups[0][0] == 190, groups
assert p.tags()[0] == ' Term', p.tags()
assert 190 < marker[1]-marker[0] < 240, marker
x=1920+groups[10][0]
click(x,23)
until(lambda:shown('LumenPlayer'),5)
player=shown('LumenPlayer')
assert player[4:]==(70,525,252),player
wait(.6)
capture('music',1920,0,900,415)
click(x,23)
until(lambda:not shown('LumenPlayer'))
print('PASS: scaled launcher, spectrum and music card',flush=True)
move(2720,312)
mod('Shift_L','2')
wait(.8)
mark=p.underline()
move(1920+mark[1]+20,27)
until(lambda:shown('LumenWorkspace'),4)
peek=shown('LumenWorkspace')
assert peek[5]==516 and peek[4]==70,peek
wait(.5)
capture('preview',1920,0,925,504)
click(peek[3]+200,peek[4]+145)
until(lambda:p.first(1)==p.start+1,4)
move(2420,280)
wait(.6)
wid=next(w[0] for w in windows('st') if w[3]>=1920)
mod('Shift_L','comma')
until(lambda:hint(wid)=='16 by 16',5)
wait(.55)
assert 'Border width: 3' in subprocess.check_output(['xwininfo','-id',wid],text=True)
assert hint(left)=='16 by 16'
print('PASS: hover and click, true keyboard move, terminal reverted to 1080p')
click(3840,24)
until(lambda:shown('DesktopCalendar') and shown('DesktopCalendar')[4]==70,6)
cal=windows('DesktopCalendar')[0]
assert cal[4:]==(70,573,720),cal
wait(.55)
capture('calendar',3450,0,800,820)
combo('Escape')
until(lambda:not windows('DesktopCalendar'))
click(1920-960,18)
until(lambda:shown('DesktopCalendar') and shown('DesktopCalendar')[4]==47,6)
other=windows('DesktopCalendar')[0]
assert other[4:]==(47,382,480),other
combo('Escape')
until(lambda:not windows('DesktopCalendar'))
for x,top,edge,center_width in [(850,47,1920,470),(2820,70,5760,705)]:
    move(x,270)
    subprocess.run(['dunstify','-a','Fixture','-t','4000','桌面通知',
                    '两块屏幕保留原生分辨率，通知会根据当前屏幕的像素密度自动调整大小。'],check=True)
    until(lambda:shown('Dunst'),5)
    # Dunst 1.12 briefly scales the X11 surface twice at MapNotify, then
    # replaces it on Expose. Measure the painted card, as for the other popups.
    wait(.25)
    note=shown('Dunst')
    assert 0 < edge-note[3]-note[5] < 32 and note[4]>=top,note
    assert (460 <= note[5] <= 490 if top==47 else 610 <= note[5] <= 645),note
    capture('notification-'+str(edge),*note[3:])
    subprocess.run(['dunstctl','close'],check=True)
    until(lambda:not shown('Dunst'),5)
    # Center the bell relative to the right edge of each real Polybar.
    click(1860 if top==47 else 5670,20)
    until(lambda:shown('DesktopNotificationCenter'),5)
    center=shown('DesktopNotificationCenter')
    assert center[4]==top and center[5]==center_width,center
    assert 0 < edge-center[3]-center[5] < 32,center
    capture('center-'+str(edge),*center[3:])
    combo('Escape')
    # Query just the known window while GTK is destroying its children.
    until(lambda:subprocess.run(['xwininfo','-id',center[0]],capture_output=True).returncode!=0)
print('PASS: per-monitor calendar, notification center and Dunst size and position')
p.lib.panel_close()
