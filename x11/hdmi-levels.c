/* VX2479-4K-HD only. Read current RandR resources and write gamma ramps only.
 * Exit 3 permits ordinary controls on a different monitor. Any other error
 * must preserve the current calibration, including an unrecognized profile. */
#include <X11/Xatom.h>
#include <X11/Xlib.h>
#include <X11/extensions/Xrandr.h>
#include <NVCtrl/NVCtrlLib.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum Action { GET, UP, DOWN, APPLY, RESET };
enum Signal { UNKNOWN, RGB, LIMITED_420, OTHER };
enum Result { OK, FAILED, USAGE, DIFFERENT };

static enum Signal signal_type(Display *d, RROutput output)
{
    unsigned char *data = NULL;
    int len = 0, event, error;
    enum Signal result = UNKNOWN;
    if (!XNVCTRLQueryExtension(d, &event, &error) ||
        !XNVCTRLQueryTargetBinaryData(d, NV_CTRL_TARGET_TYPE_X_SCREEN, DefaultScreen(d),
                                      0, NV_CTRL_BINARY_DATA_DISPLAY_TARGETS, &data, &len))
        return UNKNOWN;
    /* Display IDs may change on reconnect. Match the live RandR output ID. */
    const uint32_t *ids = (const uint32_t *)data;
    if (len >= 4 && ids && ids[0] < (unsigned)len / 4) {
        for (uint32_t i = 1; i <= ids[0]; ++i) {
            int id = ids[i], xid, space, range;
            if (!XNVCTRLQueryTargetAttribute(d, NV_CTRL_TARGET_TYPE_DISPLAY, id, 0,
                                              NV_CTRL_DISPLAY_RANDR_OUTPUT_ID, &xid) ||
                (RROutput)(uint32_t)xid != output)
                continue;
            if (!XNVCTRLQueryTargetAttribute(d, NV_CTRL_TARGET_TYPE_DISPLAY, id, 0,
                                             NV_CTRL_CURRENT_COLOR_SPACE, &space) ||
                !XNVCTRLQueryTargetAttribute(d, NV_CTRL_TARGET_TYPE_DISPLAY, id, 0,
                                             NV_CTRL_CURRENT_COLOR_RANGE, &range))
                break;
            if (space == NV_CTRL_CURRENT_COLOR_SPACE_YCbCr420 &&
                range == NV_CTRL_CURRENT_COLOR_RANGE_LIMITED)
                result = LIMITED_420;
            else if (space == NV_CTRL_CURRENT_COLOR_SPACE_RGB)
                result = RGB;
            else
                result = OTHER;
            break;
        }
    }
    XFree(data);
    return result;
}

static enum Result model(const unsigned char *edid, unsigned long n)
{
    static const unsigned char header[] = {0,255,255,255,255,255,255,0};
    static const unsigned char vx2479[] = {0x5a,0x63,0x3f,0x93};
    if (!edid || n < 128 || memcmp(edid, header, sizeof header))
        return FAILED;
    /* An incomplete or corrupt EDID cannot authorize the generic fallback. */
    unsigned char sum = 0;
    for (int i = 0; i < 128; ++i)
        sum += edid[i];
    if (sum)
        return FAILED;
    return memcmp(edid + 8, vx2479, sizeof vx2479) ? DIFFERENT : OK;
}

static enum Result identify(Display *d, RROutput output)
{
    Atom atom = XInternAtom(d, "EDID", True), type;
    int format;
    unsigned long n, left;
    unsigned char *bytes = NULL;
    enum Result result = FAILED;
    if (atom != None && XRRGetOutputProperty(d, output, atom, 0, 32, False, False,
            AnyPropertyType, &type, &format, &n, &left, &bytes) == Success && format == 8)
        result = model(bytes, n);
    XFree(bytes);
    return result;
}

static int safe_mode(const XRRCrtcInfo *crtc, const XRRModeInfo *m)
{
    if (crtc->noutput != 1 || crtc->width != 3840 || crtc->height != 2160 ||
        crtc->mode != m->id || m->width != 3840 || m->height != 2160 ||
        (m->modeFlags & (RR_Interlace | RR_DoubleScan)) || !m->hTotal || !m->vTotal)
        return 0;
    /* The KVM profile uses CTA VIC 97. adjust() still requires the actual
     * limited-range 4:2:0 signal before applying the highlight curve. */
    if (m->dotClock == 594000000)
        return m->hSyncStart == 4016 && m->hSyncEnd == 4104 && m->hTotal == 4400 &&
               m->vSyncStart == 2168 && m->vSyncEnd == 2178 && m->vTotal == 2250 &&
               (m->modeFlags & RR_HSyncPositive) && (m->modeFlags & RR_VSyncPositive);
    return lround(100.0 * m->dotClock / m->hTotal / m->vTotal) == 5994;
}

/* Preserve the original grayscale curve exactly, including round-to-even.
 * A zero level denotes the linear NVIDIA ramp used by explicit reset. */
static unsigned short sample(unsigned i, unsigned size, int level)
{
    unsigned raw = i * 65535u / (size - 1);
    if (!level)
        return raw;
    double x = raw / 257.0;
    double t = fmin(1, fmax(0, (x - 150) / 64));
    double y = x - 24 * t * t * (3 - 2 * t) + .25 * fmax(0, x - 231);
    if (y > 128)
        y = 128 + (y - 128) * (level / 100.0);
    return (unsigned short)lrint(y * 257);
}

static int level_of(const XRRCrtcGamma *g)
{
    if (g->size < 2 || g->size > 65535)
        return -1;
    int level = (int)lrint((g->red[g->size-1] / 257.0 - 128) * 100 / (237 - 128));
    int calibrated = level >= 40 && level <= 100;
    int linear = 1, expanded = g->size == 1024;
    for (int i = 0; i < g->size; ++i) {
        int v = g->red[i];
        if (v != g->green[i] || v != g->blue[i])
            return -1;
        linear &= v == sample(i, g->size, 0);
        if (expanded)
            expanded = v == (i << 6) + (i >> 5) + ((i >> 9) << 5);
        if (calibrated)
            calibrated = v == sample(i, g->size, level);
    }
    return calibrated ? level : (linear || expanded) ? 0 : -1;
}

static int next_level(int current, enum Action action, enum Signal signal)
{
    if (current < 0)
        return -1;
    if (action == GET)
        return current ? current : -1;
    if (action == RESET || (action == APPLY && signal == RGB))
        return current ? 0 : -1;
    if (signal != LIMITED_420)
        return -1;
    if (!current)
        current = 100;
    if (action == UP)
        return current > 95 ? 100 : current + 5;
    if (action == DOWN)
        return current < 45 ? 40 : current - 5;
    return current;
}

static enum Result adjust(Display *d, XRRScreenResources *res, RROutput output,
                          RRCrtc crtc, enum Action action)
{
    enum Signal signal = (action == GET || action == RESET) ? UNKNOWN : signal_type(d, output);
    XRRCrtcGamma *g = XRRGetCrtcGamma(d, crtc);
    if (!g)
        return FAILED;
    enum Result result = FAILED;
    int current = level_of(g);
    int next = next_level(current, action, signal);
    if (next < 0)
        goto done;
    if (current != next) {
        for (int i = 0; i < g->size; ++i)
            g->red[i] = g->green[i] = g->blue[i] = sample(i, g->size, next);
        /* A hotplug can reassign this CRTC during the signal query. */
        XRRScreenResources *now = XRRGetScreenResourcesCurrent(d, DefaultRootWindow(d));
        if (!now)
            goto done;
        int stable = res->timestamp == now->timestamp && res->configTimestamp == now->configTimestamp;
        XRRFreeScreenResources(now);
        if (!stable)
            goto done;
        XRRSetCrtcGamma(d, crtc, g);
        XRRCrtcGamma *actual = XRRGetCrtcGamma(d, crtc);
        int applied = actual && level_of(actual) == next;
        if (actual)
            XRRFreeGamma(actual);
        if (!applied)
            goto done;
    }
    if (action == GET || action == UP || action == DOWN)
        printf("☀ %d%%\n", next);
    result = OK;
done:
    XRRFreeGamma(g);
    return result;
}

static enum Result control(Display *d, enum Action action)
{
    XRRScreenResources *res = XRRGetScreenResourcesCurrent(d, DefaultRootWindow(d));
    if (!res)
        return FAILED;
    enum Result result = FAILED;
    for (int i = 0; i < res->noutput; ++i) {
        RROutput output = res->outputs[i];
        XRROutputInfo *o = XRRGetOutputInfo(d, res, output);
        if (!o)
            continue;
        RRCrtc id = o->crtc;
        int match = o->connection == RR_Connected && id && !strcmp(o->name, "HDMI-0");
        XRRFreeOutputInfo(o);
        if (!match)
            continue;
        result = identify(d, output);
        if (result != OK)
            break;
        result = FAILED;
        XRRCrtcInfo *crtc = XRRGetCrtcInfo(d, res, id);
        if (!crtc)
            break;
        for (int j = 0; j < res->nmode; ++j)
            if (safe_mode(crtc, &res->modes[j]) && crtc->outputs[0] == output) {
                result = adjust(d, res, output, id, action);
                break;
            }
        XRRFreeCrtcInfo(crtc);
        break;
    }
    XRRFreeScreenResources(res);
    return result;
}

int main(int argc, char **argv)
{
    static const char *const actions[] = {"get","up","down","apply","reset"};
    for (unsigned i = 0; argc == 2 && i < sizeof actions / sizeof *actions; ++i) {
        if (strcmp(argv[1], actions[i]))
            continue;
        Display *d = XOpenDisplay(NULL);
        if (!d)
            return FAILED;
        enum Result result = control(d, i);
        XCloseDisplay(d);
        return result;
    }
    fputs("usage: hdmi-levels get|up|down|apply|reset\n", stderr);
    return USAGE;
}
