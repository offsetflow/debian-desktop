"""Xvfb only. Verify physical pixel sizes and pointer maps on mixed-DPI screens."""
from pathlib import Path
import os
import subprocess
import sys
from input import Gdk, root, click, combo, move, mod, out, until, wait, windows, prop
assert os.environ['MONITOR'] == 'right' and root.get_width() == 5760
sys.path.insert(0, str(Path(os.environ['FIXTURE_REPO'])/'polybar/widgets'))
from bridge import Panel, bar_id, CLIENTS
from spectrum import COLORS, BARS

p=Panel(bar_id('right'))
assert p.bounds==(1920,0,3840,60),p.bounds
assert p.frame(bar_id('left'))==(0,0,1920,40)
assert p.scale==1.5
print('PASS: actual Polybar heights 60 & 40, desktop',p.start,flush=True)

def capture(name,x,y,w,h):
    # A full 5760x2160 software GLX frame may take longer than a popup animation.
    if name != 'meter':
        def painted():
            img=Gdk.pixbuf_get_from_window(root,x,y,w,h)
            data=img.get_pixels()
            return sum(v>185 for v in data[max(0,90-y)*img.get_rowstride()::img.get_n_channels()])>65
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

left=open_st(360)
assert hint(left)=='16 by 16',hint(left)
one=open_st(2220)
two=open_st(2230)
assert hint(one)==hint(two)=='32 by 32',(hint(one),hint(two))
frames=p.visible(p.numbers(CLIENTS),True)
a,b=sorted(frames.values())
print('native 4K tiles',a,b,flush=True)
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
assert 260 < marker[1]-marker[0] < 300, marker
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
until(lambda:windows('DesktopCalendar'),6)
cal=windows('DesktopCalendar')[0]
assert cal[5:]==(573,720),cal
wait(.55)
capture('calendar',3450,0,800,820)
combo('Escape')
until(lambda:not windows('DesktopCalendar'))
click(1920-960,18)
until(lambda:windows('DesktopCalendar'),6)
other=windows('DesktopCalendar')[0]
assert other[5:]==(382,480),other
combo('Escape')
print('PASS: physical GTK popups per monitor')
p.lib.panel_close()
