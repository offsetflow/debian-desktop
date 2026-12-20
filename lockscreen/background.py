#!/usr/bin/python3
"""Resolve wallpaper, screen layout and a private, reusable FFmpeg backdrop."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE/'x11'))
from scale_policy import output_scale
STATE = Path(os.getenv('XDG_STATE_HOME') or Path.home()/'.local/state')/'debian-desktop'


def wallpaper():
    path = os.getenv('LOCKSCREEN_WALLPAPER')
    if not path and (STATE/'wallpaper').is_file():
        path = (STATE/'wallpaper').read_text().split('\n', 1)[0]
    if path and Path(path).is_file():
        return Path(path).resolve()
    return BASE/'wallpapers/wallhaven-o5zmwm_1920x1080.png'


def monitors():
    specs = os.getenv('LOCKSCREEN_MONITORS')
    if not specs:
        specs = subprocess.check_output(['/usr/bin/xrandr','--current'],timeout=.6,
                                        text=True,stderr=subprocess.DEVNULL)
        specs = ' '.join(line for line in specs.splitlines() if ' connected ' in line)
    rects = [tuple(map(int, match)) for match in
             re.findall(r'(\d+)x(\d+)([+-]\d+)([+-]\d+)', specs)]
    rects = list(dict.fromkeys(rects))
    if not rects or any(w <= 0 or h <= 0 for w, h, x, y in rects):
        raise ValueError("no active outputs")
    left = min(0, min(x for w, h, x, y in rects))
    top = min(0, min(y for w, h, x, y in rects))
    return [(w,h,x-left,y-top) for w,h,x,y in rects]


def uhd(w, h):
    return output_scale(w, h) > 1


def overlay(rects, width, height, unit):
    # All coordinates and path data come from this file and the monitor geometry.
    # Time, date and authentication feedback are drawn live by i3lock-color.
    shapes = []
    for w,h,x,y in rects:
        shapes.append(f'''
        <g transform="translate({x} {y})">
          <rect width="{w}" height="{h}" fill="url(#shade)"/>
          <rect width="{w}" height="{h}" fill="url(#vignette)"/>
          <g transform="translate({w/2} {h*.59}) scale({unit/1080 * (1.5 if uhd(w, h) else 1)})">
            <circle r="114" fill="url(#aura)"/>
            <circle r="60" fill="none" stroke="#8DCCFF" stroke-opacity=".22" stroke-width="1"/>
            <g fill="none" stroke="#E3F6FF" stroke-linecap="round" stroke-width="3.4">
              <path d="M -11 -3 V -10 A 11 11 0 0 1 11 -10 V -3"/>
              <rect x="-17" y="-4" width="34" height="25" rx="6"/>
              <path d="M 0 6 L 0 12"/>
            </g>
          </g>
        </g>''')
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">
    <defs>
      <linearGradient id="shade" x1="0%" x2="0%" y1="0%" y2="100%">
        <stop offset="0%" stop-color="#07152C" stop-opacity=".23"/>
        <stop offset="48%" stop-color="#071B30" stop-opacity=".41"/>
        <stop offset="100%" stop-color="#051426" stop-opacity=".56"/>
      </linearGradient>
      <radialGradient id="vignette" cx="50%" cy="44%" r="71%">
        <stop offset="0%" stop-color="#08172D" stop-opacity=".18"/>
        <stop offset="45%" stop-color="#08172D" stop-opacity=".04"/>
        <stop offset="100%" stop-color="#040B1D" stop-opacity=".40"/>
      </radialGradient>
      <radialGradient id="aura">
        <stop offset="0%" stop-color="#0A84FF" stop-opacity=".14"/>
        <stop offset="45%" stop-color="#0A84FF" stop-opacity=".27"/>
        <stop offset="65%" stop-color="#0A84FF" stop-opacity=".085"/>
        <stop offset="100%" stop-color="#0A84FF" stop-opacity="0"/>
      </radialGradient>
    </defs>
    {''.join(shapes)}</svg>'''


def render(source, rects, unit, target):
    width = max(x+w for w,h,x,y in rects)
    height = max(y+h for w,h,x,y in rects)
    if width*height > 64000000:
        raise ValueError("oversize background")
    # Blur at half resolution, then fill each head independently like feh --bg-fill.
    filters = [f'color=c=0x0b1b2f:s={width}x{height}:d=1,format=rgba[base0]']
    outputs = ''.join(f'[src{i}]' for i in range(len(rects)))
    filters.append('[0:v]scale=iw/2:ih/2:flags=area,format=gbrp,'
                   'gblur=sigma=11:steps=3,split='+str(len(rects))+outputs)
    for i,(w,h,x,y) in enumerate(rects):
        filters += [
            f'[src{i}]scale={w}:{h}:force_original_aspect_ratio=increase,'
            f'crop={w}:{h},setsar=1,format=rgba[head{i}]',
            f'[base{i}][head{i}]overlay={x}:{y}:format=rgb[base{i+1}]']
    filters.append(f'[base{len(rects)}][1:v]overlay=0:0:format=rgb,format=rgb24[screen]')
    with tempfile.TemporaryDirectory(dir=target.parent, prefix='scene-') as directory:
        svg = Path(directory)/'overlay.svg'
        svg.write_text(overlay(rects,width,height,unit))
        image = Path(directory)/'image.png'
        subprocess.run(['/usr/bin/ffmpeg','-v','error','-nostdin','-filter_complex_threads','3',
                        '-threads','2','-i',source,'-i',svg,'-filter_complex',';'.join(filters),
                        '-map','[screen]','-frames:v','1','-compression_level','2',
                        '-update','1',image],check=True,timeout=2.5)
        image.replace(target)


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('--cached', action='store_true')
    parser.add_argument('--preview',type=Path)
    options=parser.parse_args()
    rects=monitors()
    # The per-head Cairo transform also scales text/rings on a single 4K display.
    unit=max(360,min(1600,min(1080 if uhd(w,h) else min(h,w*1.25) for w,h,x,y in rects)))
    source=wallpaper()
    cache=Path(os.getenv('XDG_RUNTIME_DIR') or Path.home()/'.cache')/'dwm-lumen-lock'
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    if cache.is_symlink() or cache.stat().st_uid!=os.getuid() or cache.stat().st_mode & 0o077:
        raise RuntimeError("private runtime directory required")
    meta=source.stat()
    signature=(str(source),meta.st_ino,meta.st_mtime_ns,meta.st_size,rects,Path(__file__).stat().st_mtime_ns,
               [output_scale(w,h) for w,h,x,y in rects])
    key=hashlib.sha256(json.dumps(signature).encode()).hexdigest()
    target=cache/'wallpaper.png'
    stamp=cache/'key'
    if not (stamp.exists() and stamp.read_text()==key and target.is_file() and target.stat().st_size>64):
        if options.cached:
            print(int(unit),'-')
            return
        render(source,rects,unit,target)
        stamp.write_text(key)
    if options.preview:
        import shutil
        shutil.copyfile(target,options.preview)
        print(options.preview)
    else:
        print(int(unit),target)


if __name__=='__main__':
    main()
