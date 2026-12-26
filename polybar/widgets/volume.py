"""One default-output subscription for both bars, on the existing GLib loop."""
import ctypes as ct
from pathlib import Path

from gi.repository import Gio, GLib

AUDIO = Path(__file__).resolve().parents[1] / 'audio.sh'
# pulse/def.h and pulse/subscribe.h. Do not start a sound server at login.
READY, FAILED, TERMINATED = 4, 5, 6
NOAUTOSPAWN = 1
SINK_AND_SERVER = 1 | (1 << 7)
P, I, U = ct.c_void_p, ct.c_int, ct.c_uint
State = ct.CFUNCTYPE(None, P, P)
Event = ct.CFUNCTYPE(None, P, I, U, P)
Success = ct.CFUNCTYPE(None, P, I, P)


class Pulse:
    """Keep libpulse callbacks and their GLib adapter alive until disconnect."""

    def __init__(self, changed, failed):
        self.changed, self.failed = changed, failed
        self.context = None
        self.lib = lib = ct.CDLL('libpulse.so.0')
        self.adapter = adapter = ct.CDLL('libpulse-mainloop-glib.so.0')
        for fn, result, *args in (
            (adapter.pa_glib_mainloop_new, P, P),
            (adapter.pa_glib_mainloop_get_api, P, P),
            (adapter.pa_glib_mainloop_free, None, P),
            (lib.pa_context_new, P, P, ct.c_char_p),
            (lib.pa_context_connect, I, P, ct.c_char_p, I, P),
            (lib.pa_context_set_state_callback, None, P, State, P),
            (lib.pa_context_set_subscribe_callback, None, P, Event, P),
            (lib.pa_context_get_state, I, P),
            (lib.pa_context_subscribe, P, P, I, Success, P),
            (lib.pa_operation_unref, None, P),
            (lib.pa_context_disconnect, None, P),
            (lib.pa_context_unref, None, P),
        ):
            fn.argtypes, fn.restype = args, result
        self.state = State(self.on_state)
        self.event = Event(lambda *_: self.changed())
        self.subscribed = Success(lambda _, ok, __: self.changed() if ok else self.failed())
        self.loop = adapter.pa_glib_mainloop_new(None)
        if not self.loop:
            raise OSError('Cannot create PulseAudio GLib adapter')

    def connect(self):
        api = self.adapter.pa_glib_mainloop_get_api(self.loop)
        self.context = self.lib.pa_context_new(api, b'Lumen volume')
        if not self.context:
            self.failed()
            return
        self.lib.pa_context_set_state_callback(self.context, self.state, None)
        self.lib.pa_context_set_subscribe_callback(self.context, self.event, None)
        if self.lib.pa_context_connect(self.context, None, NOAUTOSPAWN, None) < 0:
            self.failed()

    def on_state(self, context, _):
        state = self.lib.pa_context_get_state(context)
        if state == READY:
            op = self.lib.pa_context_subscribe(context, SINK_AND_SERVER, self.subscribed, None)
            if op:
                self.lib.pa_operation_unref(op)
            else:
                self.failed()
        elif state in (FAILED, TERMINATED):
            self.failed()

    def disconnect(self):
        if self.context:
            self.lib.pa_context_set_state_callback(self.context, State(), None)
            self.lib.pa_context_set_subscribe_callback(self.context, Event(), None)
            self.lib.pa_context_disconnect(self.context)
            self.lib.pa_context_unref(self.context)
            self.context = None

    def close(self):
        self.disconnect()
        self.adapter.pa_glib_mainloop_free(self.loop)


class Volume:
    def __init__(self, publish):
        self.publish = publish
        self.cancel = Gio.Cancellable()
        self.last = self.timer = self.retry = None
        self.reading = self.dirty = False
        try:
            self.pulse = Pulse(self.changed, self.failed)
        except (OSError, AttributeError):
            # Older installations without the GLib adapter share one slow reader.
            self.pulse = None
        self.connect()

    def connect(self):
        self.retry = None
        if self.pulse:
            self.pulse.disconnect()
            self.pulse.connect()
        else:
            self.failed()
        return False

    def failed(self):
        # Defer disconnect until libpulse has returned from its callback.
        if not self.retry and self.publish is not None:
            self.retry = GLib.timeout_add_seconds(5, self.connect)
            self.changed()

    def changed(self):
        # Coalesce bursts from a single device/volume change, never poll at idle.
        if self.publish is None:
            return
        if self.reading:
            self.dirty = True
        elif not self.timer:
            self.timer = GLib.timeout_add(25, self.read)

    def read(self):
        self.timer = None
        self.reading = True
        try:
            proc = Gio.Subprocess.new(['timeout', '2', str(AUDIO), 'get'],
                                      Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
            proc.communicate_utf8_async(None, self.cancel, self.received)
        except GLib.Error:
            self.reading = False
            self.failed()
        return False

    def received(self, proc, result):
        self.reading = False
        try:
            _, output, _ = proc.communicate_utf8_finish(result)
            level = output.strip() if proc.get_successful() else ''
        except GLib.Error:
            level = ''
        if self.publish is None:
            return
        if not level:
            self.failed()
        elif self.last != level:
            self.last = level
            self.publish(level)
        if self.dirty:
            self.dirty = False
            self.changed()

    def close(self):
        if self.publish is None:
            return
        self.publish = None
        self.cancel.cancel()
        if self.pulse:
            self.pulse.close()
        for timer in (self.timer, self.retry):
            if timer:
                GLib.source_remove(timer)
