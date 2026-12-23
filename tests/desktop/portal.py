"""GTK backend integration. Only the temporary X server, user and D-Bus from run.sh."""
import os
from pathlib import Path
import re
import subprocess
from gi.repository import Gio, GLib
from input import combo, move, prop, root, until, wait, windows

home = Path.home()
assert str(home).startswith('/tmp/lumen-desktop.') and root.get_width() == 5760
assert os.environ['DBUS_SESSION_BUS_ADDRESS'].startswith('unix:path=/tmp/dbus-')
module = Path(os.environ['DEBIAN_DESKTOP_PREFIX'])/'lib/debian-desktop/libportal-scale.so'
assert module.is_file()
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
name = 'org.freedesktop.impl.portal.desktop.gtk'
path = '/org/freedesktop/portal/desktop'
no_start = Gio.DBusCallFlags.NO_AUTO_START
folder = home/'Documents'
folder.mkdir(exist_ok=True)
results = {}


def owned():
    return bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus',
                         'org.freedesktop.DBus', 'NameHasOwner', GLib.Variant('(s)',(name,)),
                         None, no_start, 2000, None).unpack()[0]


def clients():
    return re.findall(r'0x[0-9a-f]+', prop(None, '_NET_CLIENT_LIST'))


def open_dialog(n, x, method='OpenFile', parent='', **options):
    move(x, 270, .3)
    base = set(clients())
    request = '/org/freedesktop/portal/desktop/request/fixture/r'+str(n)
    params = (request, 'org.example.Fixture', parent, 'Portal '+str(n))
    interface = 'FileChooser'
    if method == 'PreparePrint':
        interface = 'Print'
        args = GLib.Variant('(osssa{sv}a{sv}a{sv})', (*params, {}, {}, {}))
    elif method == 'ChooseApplication':
        interface = 'AppChooser'
        args = GLib.Variant('(ossasa{sv})', (*params[:3], ['thunar','mpv'], {}))
    else:
        options['current_folder'] = GLib.Variant('ay', os.fsencode(folder)+b'\0')
        args = GLib.Variant('(osssa{sv})', (*params, options))

    def done(conn, result):
        results[n] = conn.call_finish(result).unpack()

    bus.call(name, path, 'org.freedesktop.impl.portal.'+interface, method,
             args, None, no_start, 15000, None, done)
    until(lambda: set(clients()) - base, 5)
    wid, = set(clients()) - base
    wait(.45)
    assert 'Xdg-desktop-portal-gtk' in prop(wid, 'WM_CLASS')
    box = next(v[3:] for v in windows() if v[0] == wid)
    px, py, w, h = box
    large = x >= 1920
    print(n, method, box, flush=True)
    assert (1920 <= px and px+w <= 5760 and 60 <= py and py+h <= 2160 if large
            else 0 <= px and px+w <= 1920 and 40 <= py and py+h <= 1080), box
    if interface == 'FileChooser':
        assert (w > 1600 if large else w < 1500), box
        assert abs(px + w/2 - (3840 if large else 960)) < 20, box
        assert abs(py + h/2 - (1110 if large else 560)) < 50, box
    return wid, box


def finish(n, key='Escape'):
    combo(key)
    def complete():
        GLib.MainContext.default().iteration(False)
        return n in results
    until(complete, 5)
    wait(.25)
    status, data = results[n]
    if key == 'Return':
        assert status == 0, results[n]
    else:
        # GTK reports Esc as either CANCEL or DELETE_EVENT, depending on dialog.
        assert status in (1, 2) and not data.get('uris'), results[n]
    return data


assert not owned()
env = dict(os.environ, GTK3_MODULES=str(module), XDG_CURRENT_DESKTOP='dwm',
           GSETTINGS_BACKEND='memory', GIO_USE_VFS='local')
env.pop('GDK_SCALE',None)
backend = subprocess.Popen(['/usr/libexec/xdg-desktop-portal-gtk'], cwd=folder, env=env)
try:
    until(owned, 4)
    # A real application parent plus a parentless request like FlClash.
    move(2300, 400)
    subprocess.Popen(['st','-e','sleep','90'])
    until(lambda: windows('st'))
    parent = windows('st')[0][0]
    wait(.4)
    main, big = open_dialog(1,2400,parent='x11:'+parent)
    assert parent in prop(main,'WM_TRANSIENT_FOR')
    finish(1)
    _, small = open_dialog(2,400)
    finish(2)
    assert abs(big[2]-2*small[2])<=4 and abs(big[3]-2*small[3])<=4, (big,small)
    open_dialog(3,2400,'SaveFile',current_name=GLib.Variant('s','sample.txt'))
    assert finish(3,'Return')['uris']==[(folder/'sample.txt').as_uri()]
    assert not (folder/'sample.txt').exists()
    print('PASS: real GTK open and save, X11 parent retained, URI returned without writing')
    # Both windows must keep their own physical geometry while coexisting.
    first, before = open_dialog(4,2200,directory=GLib.Variant('b',True))
    open_dialog(5,220,'SaveFiles',files=GLib.Variant('aay',[b'first.txt\0',b'second.txt\0']))
    assert next(v[3:] for v in windows() if v[0]==first)==before
    finish(5)
    move(before[0]+100, before[1]+100,.35)
    until(lambda: first in prop(None,'_NET_ACTIVE_WINDOW'))
    finish(4)
    print('PASS: simultaneous directory and multi-save dialogs retain their scales')
    for i, method in enumerate(['ChooseApplication','PreparePrint']):
        _, normal = open_dialog(6+i*2,350,method)
        finish(6+i*2)
        _, high = open_dialog(7+i*2,2600,method)
        finish(7+i*2)
        assert high[2] >= normal[2]*1.8, (method, normal, high)
        print('PASS:', method, 'on both heads')
    # Exercise the actual selection response, not just the dialog dimensions.
    sample = folder / 'sample.txt'
    sample.write_text('fixture')
    open_dialog(10,2500)
    combo('Control_L','l')
    wait(.2)
    for c in 'sample.txt':
        combo('period' if c=='.' else c)
    wait(.45)
    assert finish(10,'Return')['uris']==[sample.as_uri()]
    print('PASS: selecting an existing file returns its URI')
    assert backend.poll() is None
finally:
    backend.terminate()
    backend.wait(timeout=4)
