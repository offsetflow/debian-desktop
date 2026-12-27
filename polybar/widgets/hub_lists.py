"""On-demand launcher, Dunst history and saved connections for the desktop hub."""
from dataclasses import dataclass
from functools import lru_cache
import os
from pathlib import Path
import re
import runpy
from shutil import which
import threading

from gi.repository import Gio, GLib

from hub_controls import run


@dataclass(frozen=True)
class Row:
    title: str
    detail: str
    icon: str
    active: bool = False
    target: object = None
    keywords: str = ''


# Aliases also cover local launchers like st with no visible .desktop file.
COMMON = (
    (('st',), '终端', 'terminal'),
    (('thunar',), '文件管理器', 'folder'),
    (('google-chrome', 'google-chrome-stable'), '谷歌浏览器', 'globe'),
    (('chromium',), '浏览器', 'globe'),
    (('firefox', 'firefox-esr'), '火狐浏览器', 'globe'),
    (('code',), '代码编辑器', 'code'),
    (('idea',), '开发工具', 'code'),
    (('pavucontrol',), '音量控制', 'settings'),
    (('FlClash',), '网络代理', 'globe'),
    (('spotify',), '音乐', 'app'),
)
ORDER = {cmd.casefold(): n for n, (commands, *_) in enumerate(COMMON) for cmd in commands}


def applications():
    rows = []
    present = set()
    for app in Gio.AppInfo.get_all():
        if not app.should_show():
            continue
        command = os.path.basename(app.get_executable() or '')
        group = ORDER.get(command.casefold())
        alias, icon = '', 'app'
        if group is not None:
            _, alias, icon = COMMON[group]
            present.add(group)
        title = app.get_display_name() or app.get_name() or command
        keys = ' '.join(filter(None, (app.get_name(), app.get_id(), alias, icon)))
        rows.append(Row(title, command, icon, target=app, keywords=keys))
    # Resolve only these known commands. Never pass search input to a shell.
    for n, (commands, title, icon) in enumerate(COMMON):
        if n not in present:
            for command in commands:
                if which(command):
                    rows.append(Row(title, command, icon, target=(command,), keywords=icon))
                    break

    def priority(row):
        command = row.detail.casefold()
        # Prefer thunar.desktop to utilities sharing the same executable.
        desktop = '' if isinstance(row.target, tuple) else (row.target.get_id() or '').casefold()
        return ORDER.get(command, len(COMMON)), desktop != command + '.desktop', row.title.casefold()
    return sorted(rows, key=priority)


def matching(rows, query):
    text = query.strip().casefold()
    if not text:
        return rows
    exact, prefix, other = [], [], []
    tokens = text.split()
    for row in rows:
        name, command = row.title.casefold(), row.detail.casefold()
        keys = ' '.join((name, command, row.keywords.casefold()))
        if text in (name, command):
            exact.append(row)
        elif name.startswith(text) or command.startswith(text):
            prefix.append(row)
        elif all(token in keys for token in tokens):
            other.append(row)
    return exact + prefix + other


def launch(target):
    # stdout is Polybar's live label and stderr belongs to details.log. Redirect
    # only the child, preserving GIO's desktop entry parsing and D-Bus activation.
    command = isinstance(target, tuple)
    if command:
        flags = Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE
        context = Gio.SubprocessLauncher.new(flags)
    else:
        context = Gio.AppLaunchContext.new()
    for name in ('GDK_SCALE', 'FONTCONFIG_FILE', 'NO_AT_BRIDGE'):
        context.unsetenv(name)
    if command:
        context.spawnv(target)
        return True
    with open(os.devnull, 'r+b') as sink:
        fd = sink.fileno()
        return target.launch_uris_as_manager_with_fds(
            [], context, GLib.SpawnFlags.SEARCH_PATH, None, None, None, None, fd, fd, fd)


def connections(page):
    wifi = page == 'wifi'
    manager = 'nmtui' if wifi else 'bluetoothctl'
    title = '管理无线网络' if wifi else '管理蓝牙设备'
    rows = []
    if wifi:
        data = run('nmcli', '-t', '-f', 'UUID,TYPE,DEVICE,NAME', 'connection', 'show')
        for line in (data or '').splitlines():
            fields = line.split(':', 3)
            if len(fields) != 4:
                continue
            uuid, kind, device, name = fields
            if kind not in ('802-11-wireless', 'wifi') or not re.fullmatch(
                    r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', uuid):
                continue
            name = re.sub(r'\\([:\\])', r'\1', name)
            active = device not in ('', '--')
            rows.append(Row(name, '已连接' if active else '已保存 · 点击连接',
                            page, active, ('nmcli', '--wait', '8', 'connection', 'up', 'uuid', uuid)))
    else:
        # The CLI's --timeout keeps a one-shot query alive until the deadline.
        # run() still bounds both subprocesses independently.
        data = run('bluetoothctl', 'devices', 'Paired')
        connected = run('bluetoothctl', 'devices', 'Connected') if data else ''
        pattern = re.compile(r'^Device ((?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}) (.+)$', re.M)
        live = dict(pattern.findall(connected or ''))
        for address, name in pattern.findall(data or ''):
            active = address in live
            rows.append(Row(name, '已连接' if active else '已配对 · 点击连接',
                            page, active, ('bluetoothctl', '--timeout', '8', 'connect', address)))
    rows.sort(key=lambda row: (not row.active, row.title.casefold()))
    status = '打开终端'
    if not rows:
        status = '暂无已保存的网络' if wifi else '暂无已配对的设备'
        if data is None:
            status = '暂时无法读取列表'
    if which('st') and which(manager):
        rows.append(Row(title, status + ' · ' + manager, 'settings', target=('st', '-e', manager)))
    return rows, status


@lru_cache(maxsize=1)
def history_module():
    # Load only on the first visit. Reuse Dunst's asynchronous, serialized API.
    path = Path(__file__).resolve().parents[1] / 'notification-center.py'
    return runpy.run_path(str(path), run_name='hub_history')


def background(work, done):
    def worker():
        try:
            result = work()
        except (GLib.Error, OSError):
            result = None
        GLib.idle_add(done, result)
    threading.Thread(target=worker, daemon=True, name='hub-list').start()


class Lists:
    def __init__(self, changed, notify, dismiss):
        self.changed, self.notify, self.dismiss = changed, notify, dismiss
        self.history = self.timer = None
        self.connecting = set()
        self.launching = False
        self.hide()

    def hide(self):
        if self.timer:
            GLib.source_remove(self.timer)
        if self.history:
            self.history.cancel.cancel()
        self.page = self.history = self.timer = self.enabled = self.session = None
        self.loading = False
        self.items = self.apps = []
        self.query = self.message = ''

    def show(self, page, enabled=None):
        self.hide()
        session = self.session = object()
        self.page = page
        self.message = '正在加载…'
        if page == 'notes':
            self.history = history_module()['History'](self.notes, self.dismiss)
            self.timer = GLib.timeout_add_seconds(2, self.refresh_history)
        elif page in ('wifi', 'bluetooth') and enabled is not True:
            name = 'Wi-Fi' if page == 'wifi' else '蓝牙'
            self.message = name + (' 已关闭' if enabled is False else ' 暂不可用')
        elif page in ('search', 'wifi', 'bluetooth'):
            self.loading = True
            work = applications if page == 'search' else lambda: connections(page)
            background(work, lambda result: self.loaded(session, result))
        self.enabled = enabled
        self.changed()

    def set_radio(self, page, enabled):
        # A new session also invalidates the pre-toggle query when the adapter
        # was switched off and back on before that query returned.
        if page in ('wifi', 'bluetooth') and self.page == page and enabled is not self.enabled:
            self.show(page, enabled)

    def loaded(self, session, result):
        if self.session is not session:
            return
        self.loading = False
        if result is None:
            self.message = '暂时无法读取列表'
        elif self.page == 'search':
            self.apps = result
            self.filter(self.query)
            return
        else:
            self.items, status = result
            self.message = '' if self.items else status
        self.changed()

    def filter(self, text):
        if self.page == 'search':
            self.query = text
            self.items = matching(self.apps, text)
            if not self.loading:
                self.message = '' if self.items else '未找到匹配的应用'
            self.changed()

    def refresh_history(self):
        if not self.history:
            return False
        self.history.request()
        return True

    def notes(self, notes, error):
        if self.page != 'notes':
            return
        relative_time = history_module()['relative_time']
        items = [
            Row(note.summary or note.appname, ' · '.join(filter(None, (
                note.appname, relative_time(note.timestamp), note.body))),
                'bell', target=note.notification_id)
            for note in notes]
        message = error or ('' if items else '暂无通知')
        if items != self.items or message != self.message:
            self.items, self.message = items, message
            self.changed()

    def remove(self, index):
        if self.history and 0 <= index < len(self.items):
            self.history.request('history-rm', self.items[index].target)

    def activate(self, index):
        if not 0 <= index < len(self.items):
            return
        row = self.items[index]
        page, session = self.page, self.session
        if page == 'notes':
            self.notify(row.detail or row.title)
        elif page == 'search' or row.icon == 'settings':
            if not self.launching:
                self.launching = True

                def launched(ok):
                    self.launching = False
                    if self.session is session and row in self.items:
                        if ok:
                            self.dismiss()
                        else:
                            self.notify('无法打开应用')
                background(lambda: launch(row.target), launched)
        elif row.active:
            self.notify('已连接')
        elif self.enabled and page not in self.connecting:
            self.connecting.add(page)
            self.notify('正在连接 ' + row.title)

            def connected(result):
                self.connecting.discard(page)
                if self.session is session:
                    self.notify('已连接' if result is not None else '连接失败，请检查设备或网络')
                    self.show(page, self.enabled)
            background(lambda: run(*row.target, timeout=10), connected)
