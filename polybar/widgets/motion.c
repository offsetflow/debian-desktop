/* Dedicated connection: selecting XI2 events must not replace GTK's masks.
 * Only report that the pointer moved. Do not inspect valuators or keys. */
#include <stddef.h>
#include <X11/Xlib.h>
#include <X11/extensions/XInput2.h>

static Display *display;
static int opcode;

void motion_close(void) {
    if (display) XCloseDisplay(display);
    display = NULL;
}

int motion_open(void) {
    int event, error, major = 2, minor = 0;
    display = XOpenDisplay(NULL);
    if (!display) return -1;
    unsigned char bits[XIMaskLen(XI_RawMotion)] = {0};
    XISetMask(bits, XI_RawMotion);
    XIEventMask mask = {XIAllMasterDevices, sizeof(bits), bits};
    if (!XQueryExtension(display, "XInputExtension", &opcode, &event, &error) ||
        XIQueryVersion(display, &major, &minor) != Success ||
        XISelectEvents(display, DefaultRootWindow(display), &mask, 1) != Success) {
        motion_close();
        return -1;
    }
    XFlush(display);
    return ConnectionNumber(display);
}

int motion_drain(void) {
    int moved = 0;
    while (XPending(display)) {
        XEvent e;
        XNextEvent(display, &e);
        if (e.type == GenericEvent && e.xcookie.extension == opcode &&
            e.xcookie.evtype == XI_RawMotion)
            moved = 1;
    }
    return moved;
}
