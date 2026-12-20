"""Inspect actual Polybar glyphs on the isolated GTK desktop."""
import os
from pathlib import Path
import sys
from input import Gdk,root,click,combo,until,windows,wait,out

ui=Path(os.environ['FIXTURE_REPO'])
assert str(ui).startswith('/tmp/lumen-desktop.')
sys.path.insert(0,str(ui/'polybar/widgets'))
from bridge import Panel, bar_id
from spectrum import BARS, COLORS

combo('Alt_L','Shift_L','Return')
until(lambda:len(windows('st'))==1)
wait(.6)
im=Gdk.pixbuf_get_from_window(root,0,0,410,36)
im.savev(str(out/'thin-meter.png'),'png',[],[])
pix=im.get_pixels()
colors={bytes.fromhex(color[1:]) for color in COLORS}
def lit(x,y):
    start=y*im.get_rowstride()+x*im.get_n_channels()
    px = pix[start:start+3]
    return px[2]>190 and any(max(abs(a-b) for a,b in zip(px,color))<22 for color in colors)
# Start at the end of the actual active tab. App labels can change width.
edge=Panel(bar_id(os.environ['MONITOR'])).underline()[1]
levels={x:[y for y in range(36) if lit(x,y)] for x in range(edge,410)}
hits=[x for x,ys in levels.items() if ys]
assert hits, 'No spectrum glyphs'
groups=[]
for x in hits:
    if not groups or groups[-1][-1]!=x-1:
        groups.append([])
    groups[-1].append(x)
heights=[len(levels[group[len(group)//2]]) for group in groups]
print('bars, envelope, sample heights:',len(groups),(hits[0],hits[-1]),heights,flush=True)
print('widths',list(map(len,groups)), 'y',min(min(v) for v in levels.values() if v),max(max(v) for v in levels.values() if v),flush=True)
assert len(groups)==BARS and 24<=max(heights)<=26
assert all(len(g)<=3 and len(g)>=1 for g in groups)
centers=[g[len(g)//2] for g in groups]
assert all(b-a==5 for a,b in zip(centers,centers[1:]))
lit_y=[v for ys in levels.values() for v in ys]
assert min(lit_y)>=3 and max(lit_y)<=33, (min(lit_y),max(lit_y))
click(centers[BARS//2],18)
until(lambda:windows('LumenPlayer'),2)
print(f'PASS: {BARS} bars, three-pixel strokes, five-pixel pitch and music card opened')
