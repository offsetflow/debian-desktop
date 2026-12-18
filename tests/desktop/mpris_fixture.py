"""A silent MPRIS object on the disposable desktop's private D-Bus."""
import os
from pathlib import Path
import sys

import cairo
from gi.repository import Gio, GLib

assert os.environ['LAB_DISPLAY']=='1' and '/xvfb-run.' in os.environ['XAUTHORITY']
assert os.environ['DBUS_SESSION_BUS_ADDRESS'].startswith('unix:path=/tmp/dbus-')
assert str(Path.home()).startswith('/tmp/lumen-desktop.')
sys.path.insert(0,os.environ['FIXTURE_REPO']+'/polybar/widgets')
from cover import landscape
from spectrum import PLAYER, PATH, PREFIX

art = Path.home()/'test-art.png'
source=cairo.ImageSurface(cairo.FORMAT_RGB24,360,360)
cr=cairo.Context(source)
landscape(cr,0,0,360)
source.write_to_png(str(art))
calls=Path.home()/'actions'
bus=Gio.bus_get_sync(Gio.BusType.SESSION,None)
name=PREFIX+'spotify.fixture'
loop=GLib.MainLoop()
titles=['暮色航线','北境来信 · 第二乐章 霜雪覆盖的山与湖泊','雾中山谷']
index=0
pos=84000000
status='Paused'
types={'PlaybackStatus':'s','Metadata':'a{sv}','Position':'x','Rate':'d',
       'CanPlay':'b','CanPause':'b','CanGoNext':'b','CanGoPrevious':'b','CanSeek':'b','CanControl':'b'}
xml = '<node><interface name="'+PLAYER+'">' + ''.join(
    f'<property name="{key}" type="{typ}" access="read"/>' for key,typ in types.items())+'''
    <method name="PlayPause"/><method name="Next"/><method name="Previous"/>
    <method name="SetPosition"><arg name="TrackId" type="o" direction="in"/><arg name="Position" type="x" direction="in"/></method>
    <signal name="Seeked"><arg type="x" name="Position"/></signal>
    </interface></node>'''
info=Gio.DBusNodeInfo.new_for_xml(xml)
def get(bus,sender,path,iface,prop):
    attrs={'PlaybackStatus':status,'Metadata':{
      'mpris:trackid': GLib.Variant('o',f'/test/track/{index}'),
      'mpris:artUrl':GLib.Variant('s',art.as_uri() if index==0 else ''),
      'mpris:length': GLib.Variant('x',236000000),
      'xesam:title':GLib.Variant('s',titles[index]),
      'xesam:artist':GLib.Variant('as',['远山']),
      'xesam:album':GLib.Variant('s','沿岸')},
      'Rate':1.,'Position':pos}
    return GLib.Variant(types[prop],attrs.get(prop,True))

def action(bus,sender,path,iface,method,params,invocation):
    global status,pos,index
    if method=='PlayPause':
        status='Playing' if status=='Paused' else 'Paused'
    elif method in ('Next','Previous'):
        index=(index+(1 if method=='Next' else -1))%3
        pos=0
    elif method=='SetPosition':
        track,pos=params.unpack()
        assert track==f'/test/track/{index}'
    with calls.open('a') as out:
        out.write(f'{method} {status} {index} {pos}\n')
    invocation.return_value(None)
    if method=='SetPosition':
        bus.emit_signal(None,PATH,PLAYER,'Seeked',GLib.Variant('(x)',(pos,)))
    changed={key:get(bus,sender,path,iface,key) for key in ['PlaybackStatus','Metadata','Position']}
    bus.emit_signal(None,PATH,'org.freedesktop.DBus.Properties','PropertiesChanged',
                    GLib.Variant('(sa{sv}as)',(PLAYER,changed,[])))

bus.register_object(PATH,info.interfaces[0],action,get,None)
Gio.bus_own_name_on_connection(bus,name,Gio.BusNameOwnerFlags.NONE,lambda *_:calls.touch(),None)
loop.run()
