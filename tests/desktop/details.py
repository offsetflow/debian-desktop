"""XTEST only on an authenticated throwaway X server run by tests/desktop/run.sh."""
import os
from pathlib import Path
import subprocess
import sys

from input import (active, button, click, combo, key, move, prop,
                   shot, wait, windows, until)
assert str(Path.home()).startswith('/tmp/lumen-desktop.')
assert os.environ['DBUS_SESSION_BUS_ADDRESS'].startswith('unix:path=/tmp/dbus-')
ui=Path(os.environ['FIXTURE_REPO'])
sys.path.insert(0,str(ui/'polybar/widgets'))
from layout import Box
from bridge import Panel,bar_id,CLIENTS

def shown(cls):
    for row in windows('Lumen'+cls):
        data=subprocess.run(['xwininfo','-id',row[0]],capture_output=True,text=True)
        if 'Map State: IsViewable' in data.stdout:
            return Box(*row[3:])
    return None

def ready(cls,timeout=2):
    until(lambda:shown(cls),timeout)
    wait(.28)
    return shown(cls)

def gone(cls):
    until(lambda:not shown(cls))

def drag(start,end,cancel=False):
    move(*start)
    key('Alt_L',1)
    key('Shift_L',1)
    button(1,1)
    for i in range(1,9):
        move(*(a+(b-a)*i/8 for a,b in zip(start,end)),pause=.02)
    ready('Lift')
    mark = ready('Drop')
    print('drag shown',mark,end,flush=True)
    assert mark.contains(*end)
    if cancel:
        combo('Escape')
        gone('Drop')
    else:
        shot('drop-main' if mark.y==45 else 'drop')
    button(1,0)
    key('Shift_L',0)
    key('Alt_L',0)
    wait(.43)
    gone('Lift')
    gone('Drop')

def order():
    frames=panel.visible(panel.numbers(CLIENTS),True)
    return sorted(frames,key=frames.get) if len(frames)>1 else []

terminals={}
def st(sample):
    cmd = ['st','-e','/bin/sh','-c', r'printf "%b" "$1"; exec sleep 300','sh',sample]
    before={w[0] for w in windows('st')}
    proc=subprocess.Popen(cmd)
    until(lambda:len(windows('st'))>len(before))
    opened=next(w for w in windows('st') if w[0] not in before)
    terminals[int(opened[0],16)]=proc
    wait(.4)

panel=Panel(bar_id(os.environ['MONITOR']))
left=panel.area.x
if os.environ['MONITOR']=='right':
    assert left==1280 and panel.start==9, (left,panel.start)
    move(220,280)
    panel.lib.panel_switch(1)
    until(lambda:panel.first(1)==1)
    panel.lib.panel_switch(0)
    until(lambda:panel.first(1)==0)
    st('Secondary')
    move(left+320,290)
    panel.lib.panel_switch(10)
    until(lambda:panel.first(1)==10)
    panel.lib.panel_switch(9)
    wait(.24)
    assert panel.first(1)==9
    other=next(w for w in windows('st') if w[3]<1280 and w[3]>=0)
    print('secondary area',other[3:],'primary',panel.area,flush=True)
stamp=prop(panel.bar,'_DWM_LUMEN_DETAILS')
print(stamp,flush=True)
assert '= ' in stamp
move(left+320,290)
prompt=r'\033[38;5;85mdev\033[0m \033[38;5;117m~/dwm\033[0m $ '
st(prompt+r'cat config.h\n\n\033[38;5;110m/* appearance */\033[0m\n\033[38;5;141mstatic const \033[38;5;117munsigned int\033[0m\n    borderpx = \033[38;5;216m3\033[0m,\n    gappx    = \033[38;5;216m5\033[0m;\n\n\033[38;5;141mstatic const \033[38;5;117mchar\033[0m *focus\n    = \033[38;5;85m"#0A84FF"\033[0m;\n\n'+prompt)
st(prompt+r'ls -1\n\033[38;5;110mconfig.h\ndrw.c\ndwm.c\nMakefile\nmotion.h\noverview.h\033[0m\n\n'+prompt)
st(prompt+r'uname -s\n\033[38;5;81mLinux\033[0m\n\n'+prompt)
print('base',order(),panel.tags(),panel.underline(),flush=True)
assert len(order())==3
# A stale ID or a bar without a dwm client record must not discard the rest
# of the batch. The preview and the drag guard use the same geometry.
live = panel.numbers(CLIENTS)
frames = {}
batched = panel.workspaces([0, *live, panel.bar], frames)
assert frames == panel.visible(live, True)
assert batched == panel.workspaces(live)
assert panel.visible([]) == {}
if os.environ['LAB_DETAILS'] == 'grid':
    combo('Alt_L','Control_L','Shift_L','2')
    combo('Alt_L','Shift_L','space')
    wait(.5)
    initial=order()
    _,views=panel.workspaces(panel.numbers(CLIENTS))
    assert len(views[0])==3 and len(views[1])==1
    assert set(views[1]) < set(views[0])
    drag(panel.frame(initial[0]).center,panel.frame(initial[-1]).center)
    assert order()==initial[::-1]
    _,after=panel.workspaces(panel.numbers(CLIENTS))
    assert set(views[1])==set(after[1])
    print('PASS: nonadjacent grid swap and multi-tag membership')
    panel.lib.panel_close()
    sys.exit(0)
before=order()
drag(panel.frame(before[0]).center,panel.frame(before[1]).center)
assert order()==[before[1],before[0],before[2]], (before,order())
assert int(active(),16)==before[0]
shot('swapped')
before=order()
drag(panel.frame(before[2]).center,panel.frame(before[0]).center,True)
assert order()==before
drag(panel.frame(before[1]).center,panel.frame(before[2]).center)
assert order()==[before[0],before[2],before[1]]
assert int(active(),16)==before[1]
print('PASS: Alt+Shift+left, hover geometry, exact swaps, Escape and post-drop focus',flush=True)
st(prompt+r'printf "DEBIAN"\n\033[38;5;203m    _,g$$$$$gg.\n  ,g$P"     "Y$$.\n ,$"   ,g$$g.  Yb\n,$"   ,$"   Yb  $\n$     "$.   ,d"\nY.      "gggP"\n "Y$._\n    "$$gg.\033[0m\n\n'+prompt)
combo('Alt_L','Shift_L','2')
wait(.55)
print('workspace labels:',panel.tags(),'marker',panel.underline(),flush=True)
cur=active()
assert len(order())==3
move(left+panel.underline()[1]+15,18)
wait(.09)
assert not shown('Workspace')
peek=ready('Workspace')
assert active()==cur and panel.first(1)==panel.start
img=shot('peek')
assert peek.y==47 and peek.w>=300 and peek.x>=left
move(*peek.center)
wait(.4)
assert shown('Workspace')
click(*peek.center)
gone('Workspace')
until(lambda:panel.first(1)==panel.start+1)
wait(.32)
assert len(panel.visible(panel.numbers(CLIENTS)))==1
print('PASS: 230ms hover, no focus theft, click peek to visit a second tag',flush=True)
move(left+55,18)
ready('Workspace')
shot('peek-tiles')
move(left+1000,550)
gone('Workspace')
combo('Alt_L','1')
wait(.6)
assert panel.first(1)==panel.start and len(order())==3
print('PASS: multi-window preview and pointer-leave dismissal',flush=True)
current=active()
music_x=left+panel.underline()[1]+31+24
shot('music-location')
click(music_x,18)
box=ready('Player')
shot('no-player')
assert active()==current
click(music_x,18)
gone('Player')
fake=subprocess.Popen([sys.executable,str(Path(__file__).with_name('mpris_fixture.py'))])
calls=Path.home()/'actions'
try:
    until(calls.is_file)
    wait(.4)
    click(music_x,18)
    box=ready('Player')
    assert active()==current
    x,y=box.x,box.y
    move(x+58,y+50)
    wait(.5)
    music=shot('music')
    def cover_pixel(img):
        i=(y+65)*img.get_rowstride()+(x+78)*img.get_n_channels()
        return img.get_pixels()[i:i+3]
    assert cover_pixel(music)[0]>225,cover_pixel(music)
    def send(k,line):
        click(x+k,y+101)
        until(lambda:line in calls.read_text())
        wait(.36)
    send(217,'PlayPause Playing 0')
    send(272,'Next Playing 1')
    next_track=shot('music-next')
    assert cover_pixel(next_track)[0]<170,cover_pixel(next_track)
    send(162,'Previous Playing 0')
    click(x+175,y+147)
    until(lambda:'SetPosition' in calls.read_text())
    assert 116000000<int(calls.read_text().strip().split()[-1])<120000000, calls.read_text()
    send(217,'PlayPause Paused 0')
    print(calls.read_text(),flush=True)
    move(left+1000,560)
    gone('Player')
    print('PASS: MPRIS actions and seek on mock player only, no focus theft and popup dismissed')
finally:
    fake.terminate()
    fake.wait(timeout=3)
if left:
    initial=order()
    move(*panel.frame(initial[0]).center)
    key('Alt_L',1); key('Shift_L',1); button(1,1)
    move(*panel.frame(initial[1]).center)
    ready('Drop')
    move(500,380)
    gone('Drop')
    button(1,0); key('Shift_L',0); key('Alt_L',0)
    assert order()==initial
    move(90,18)
    wait(.40)
    assert not shown('Workspace') and not shown('Player')
    assert next(w for w in windows('st') if w[0]==other[0])[3:]==other[3:]
    print('PASS: offset right-hand primary, primary-only popups and unchanged left bar/client')
if os.environ.get('LAB_DETAILS')=='stress':
    # Fast press-move-release cycles. No synthetic input outside Xvfb.
    for n in range(18):
        base=order()
        i,j=n%3,(n+1+n//3%2)%3
        want=base[:]
        want[i],want[j]=base[j],base[i]
        move(*panel.frame(base[i]).center)
        key('Alt_L',1); key('Shift_L',1); button(1,1)
        move(*panel.frame(base[j]).center,pause=.010)
        button(1,0); key('Shift_L',0); key('Alt_L',0)
        until(lambda:order()==want)
        gone('Drop'); gone('Lift')
    print('PASS: 18 rapid swaps')
    move(*panel.frame(order()[0]).center)
    key('Alt_L',1); button(1,1)
    move(415,330)
    move(515,360)
    button(1,0); key('Alt_L',0)
    wait(.3)
    assert not shown('Drop') and not shown('Lift')
    assert len(panel.visible(panel.numbers(CLIENTS),True))==2
    combo('Alt_L','Shift_L','f')
    until(lambda:len(order())==3)
    print('PASS: unmodified Alt+left floating gesture and Alt+Shift+F')
    combo('Alt_L','m')
    wait(.32)
    assert not order()
    key('Alt_L',1); key('Shift_L',1); button(1,1)
    move(765,415)
    assert not shown('Drop') and not shown('Lift')
    button(1,0); key('Shift_L',0); key('Alt_L',0)
    combo('Alt_L','t')
    until(lambda:len(order())==3)
    print('PASS: monocle ignored and pointer returned')
    old=order()
    move(*panel.frame(old[0]).center)
    key('Alt_L',1); key('Shift_L',1); button(1,1)
    move(*panel.frame(old[1]).center)
    ready('Drop')
    terminals[old[1]].terminate()
    terminals[old[1]].wait(timeout=3)
    gone('Drop'); gone('Lift')
    button(1,0); key('Shift_L',0); key('Alt_L',0)
    until(lambda:order()==[old[0],old[2]])
    print('PASS: drop cancelled when target exited')
panel.lib.panel_close()
