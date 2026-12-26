/* All writes are intercepted. This fixture never opens an X display. */
#include <assert.h>
#include <stdlib.h>
#include <X11/extensions/Xrandr.h>
#include <NVCtrl/NVCtrlLib.h>

static XRRCrtcGamma *saved;
static int writes, stale, ignore_write;
static XRRScreenResources snapshot;
static RRCrtc device = 51;

static XRRCrtcGamma *read_gamma(Display *d, RRCrtc crtc)
{
    assert(!d && crtc == device);
    XRRCrtcGamma *copy = XRRAllocGamma(saved->size);
    for (int i = 0; i < saved->size; i++) {
        copy->red[i] = saved->red[i];
        copy->green[i] = saved->green[i];
        copy->blue[i] = saved->blue[i];
    }
    return copy;
}

static void write_gamma(Display *d, RRCrtc crtc, XRRCrtcGamma *table)
{
    assert(!d && crtc == device && table->size == saved->size && !stale);
    ++writes;
    if (!ignore_write)
        for (int i = 0; i < table->size; i++) {
            saved->red[i] = table->red[i];
            saved->green[i] = table->green[i];
            saved->blue[i] = table->blue[i];
        }
}

static XRRScreenResources *resources(Display *d, Window root)
{
    assert(!d && !root);
    snapshot.configTimestamp = stale;
    return &snapshot;
}

static int space, range, missing;
static Bool query(Display *d, int kind, int id, unsigned int mask,
                  unsigned int attribute, int *value)
{
    assert(!d && kind == NV_CTRL_TARGET_TYPE_DISPLAY && !mask);
    if (attribute == NV_CTRL_DISPLAY_RANDR_OUTPUT_ID) {
        *value = id == 12 ? 446 : 479;
        return True;
    }
    assert(id == 12);
    if (missing)
        return False;
    *value = attribute == NV_CTRL_CURRENT_COLOR_SPACE ? space : range;
    return True;
}

static Bool devices(unsigned char **data, int *len)
{
    int *ids = malloc(3 * sizeof *ids);
    ids[0] = 2;
    ids[1] = 3;
    ids[2] = 12;
    *data = (unsigned char *)ids;
    *len = 3 * sizeof *ids;
    return True;
}

#undef DefaultRootWindow
#define DefaultRootWindow(d) 0
#define XNVCTRLQueryExtension(d,e,r) ((void)(e), (void)(r), True)
#define XNVCTRLQueryTargetBinaryData(d,t,s,m,a,p,l) devices(p,l)
#define XNVCTRLQueryTargetAttribute query
#define XRRGetCrtcGamma read_gamma
#define XRRSetCrtcGamma write_gamma
#define XRRGetScreenResourcesCurrent resources
#define XRRFreeScreenResources(res) ((void)(res))
#define main controller_main
#include "../x11/hdmi-levels.c"
#undef main

static void check_guard(void)
{
    unsigned char edid[128] = {0,255,255,255,255,255,255,0,0x5a,0x63,0x3f,0x93};
    for (int i=0; i<127; ++i)
        edid[127] -= edid[i];
    assert(model(edid, 128) == OK && model(edid, 127) == FAILED);
    edid[10] ^= 1;
    assert(model(edid, 128) == FAILED);
    ++edid[127];
    assert(model(edid, 128) == DIFFERENT);
    edid[0] ^= 1;
    assert(model(edid, 128) == FAILED);
    XRRCrtcInfo info = {.noutput=1, .width=3840, .height=2160, .mode=0x1c0};
    XRRModeInfo m = {.id=0x1c0, .width=3840, .height=2160, .dotClock=593410000,
                     .hTotal=4400, .vTotal=2250};
    assert(safe_mode(&info, &m));
    m.dotClock = 594000000;
    assert(!safe_mode(&info, &m));
    m.hSyncStart = 4016; m.hSyncEnd = 4104;
    m.vSyncStart = 2168; m.vSyncEnd = 2178;
    m.modeFlags = RR_HSyncPositive | RR_VSyncPositive;
    assert(safe_mode(&info, &m));
    m.modeFlags |= RR_DoubleScan;
    assert(!safe_mode(&info, &m));
    m.modeFlags &= ~RR_DoubleScan;
    ++m.hSyncStart;
    assert(!safe_mode(&info, &m));
    --m.hSyncStart;
    m.dotClock = 533280000; m.hTotal = 4000; m.vTotal = 2222;
    assert(!safe_mode(&info, &m));
    m.hSyncStart = 3888; m.hSyncEnd = 3920;
    m.vSyncStart = 2163; m.vSyncEnd = 2168;
    assert(safe_mode(&info, &m) == DIRECT);
    ++m.vSyncStart;
    assert(!safe_mode(&info, &m));
    --m.vSyncStart;
    m.modeFlags = RR_HSyncNegative | RR_VSyncPositive;
    assert(!safe_mode(&info, &m));
    m.hTotal = 4400; m.vTotal = 2250;
    m.dotClock = 593410000;
    m.modeFlags = RR_Interlace;
    assert(!safe_mode(&info, &m));
    m.modeFlags = 0;
    info.noutput = 2;
    assert(!safe_mode(&info, &m));
    info.noutput = 1;
    ++info.mode;
    assert(!safe_mode(&info, &m));
}

static void check_adjust(void)
{
    XRRScreenResources current = {0};
    saved = XRRAllocGamma(1024);
    for (int i = 0; i < 1024; i++)
        saved->red[i] = saved->green[i] = saved->blue[i] =
            (i << 6) + (i >> 5) + ((i >> 9) << 5);
    space = 3; range = 1;
    assert(level_of(saved) == 0 && signal_type(NULL, 446) == LIMITED_420);
    assert(signal_type(NULL, 447) == UNKNOWN);
    assert(adjust(NULL, &current, 446, device, APPLY, LEGACY) == OK && level_of(saved) == 100);
    assert(adjust(NULL, &current, 446, device, APPLY, LEGACY) == OK && writes == 1);
    assert(adjust(NULL, &current, 446, device, DOWN, LEGACY) == OK && level_of(saved) == 95);
    assert(adjust(NULL, &current, 446, device, GET, LEGACY) == OK && writes == 2);
    missing = 1;
    assert(adjust(NULL, &current, 446, device, APPLY, LEGACY) == FAILED);
    assert(adjust(NULL, &current, 446, device, DOWN, LEGACY) == FAILED);
    missing = 0;
    stale = 1;
    assert(adjust(NULL, &current, 446, device, UP, LEGACY) == FAILED && writes == 2);
    stale = 0;
    range = 0;
    assert(adjust(NULL, &current, 446, device, DOWN, LEGACY) == FAILED && writes == 2);
    space = 0;
    assert(adjust(NULL, &current, 446, device, APPLY, LEGACY) == OK && level_of(saved) == 0);
    assert(writes == 3);
    saved->blue[700] -= 40;
    space = 3; range = 1;
    assert(adjust(NULL, &current, 446, device, APPLY, LEGACY) == FAILED);
    assert(adjust(NULL, &current, 446, device, RESET, LEGACY) == FAILED && writes == 3);
    saved->blue[700] += 40;
    ignore_write = 1;
    assert(adjust(NULL, &current, 446, device, UP, LEGACY) == FAILED && writes == 4);
    assert(next_level(100, UP, LIMITED_420) == 100 && next_level(40, DOWN, LIMITED_420) == 40);
    XRRFreeGamma(saved);
}

static void check_direct(void)
{
    XRRScreenResources current = {0};
    int kind;
    writes = ignore_write = stale = missing = 0;
    saved = XRRAllocGamma(1024);
    for (int expanded = 0; expanded < 2; ++expanded) {
        space = NV_CTRL_CURRENT_COLOR_SPACE_RGB;
        range = NV_CTRL_CURRENT_COLOR_RANGE_FULL;
        unsigned short baseline[1024];
        for (int i = 0; i < 1024; ++i) {
            baseline[i] = expanded ? (i << 6) + (i >> 5) + ((i >> 9) << 5) : i*65535/1023;
            saved->red[i] = saved->green[i] = saved->blue[i] = baseline[i];
        }
        int before = writes;
        assert(adjust(NULL, &current, 446, device, GET, DIRECT) == OK);
        assert(adjust(NULL, &current, 446, device, UP, DIRECT) == OK && writes == before);
        for (int n = 1; n <= 24; ++n) {
            int value = n <= 12 ? 100 - 5*n : 40 + 5*(n-12);
            assert(adjust(NULL, &current, 446, device, n <= 12 ? DOWN : UP, DIRECT) == OK);
            assert(rgb_level(saved, &kind) == value && kind == expanded);
            for (int i = 0; i < 1024; ++i)
                assert(saved->red[i] == (baseline[i]*value + 50)/100);
            assert(adjust(NULL, &current, 446, device, APPLY, DIRECT) == OK && writes == before + n);
            if (value == 40)
                assert(adjust(NULL, &current, 446, device, DOWN, DIRECT) == OK && writes == before + n);
        }
        assert(!memcmp(saved->red, baseline, sizeof baseline));
        assert(adjust(NULL, &current, 446, device, DOWN, DIRECT) == OK);
        assert(adjust(NULL, &current, 446, device, RESET, DIRECT) == OK);
        assert(!memcmp(saved->red, baseline, sizeof baseline));
    }
    int before = writes;
    range = NV_CTRL_CURRENT_COLOR_RANGE_LIMITED;
    assert(adjust(NULL, &current, 446, device, DOWN, DIRECT) == FAILED);
    space = NV_CTRL_CURRENT_COLOR_SPACE_YCbCr420;
    assert(adjust(NULL, &current, 446, device, APPLY, DIRECT) == FAILED);
    space = NV_CTRL_CURRENT_COLOR_SPACE_RGB;
    range = NV_CTRL_CURRENT_COLOR_RANGE_FULL;
    missing = 1;
    assert(adjust(NULL, &current, 446, device, DOWN, DIRECT) == FAILED);
    missing = 0;
    stale = 1;
    assert(adjust(NULL, &current, 446, device, DOWN, DIRECT) == FAILED);
    stale = 0;
    saved->red[41]--;
    assert(adjust(NULL, &current, 446, device, DOWN, DIRECT) == FAILED);
    saved->green[41]--;
    saved->blue[41]--;
    assert(adjust(NULL, &current, 446, device, RESET, DIRECT) == FAILED && writes == before);
    for (int i = 0; i < 1024; ++i)
        saved->red[i] = saved->green[i] = saved->blue[i] = sample(i, 1024, 100);
    assert(adjust(NULL, &current, 446, device, DOWN, DIRECT) == FAILED);
    assert(adjust(NULL, &current, 446, device, APPLY, DIRECT) == OK && level_of(saved) == 0);
    ignore_write = 1;
    assert(adjust(NULL, &current, 446, device, DOWN, DIRECT) == FAILED);
    XRRFreeGamma(saved);
}

int main(int argc, char **argv)
{
    if (argc == 2 && !strcmp(argv[1], "rgb")) {
        check_direct();
        return 0;
    }
    if (argc == 3) {
        int n = atoi(argv[1]), value = atoi(argv[2]);
        for (int i=0; i<n; ++i)
            printf("%u ", sample(i, n, value));
        return 0;
    }
    check_guard();
    check_adjust();
    return 0;
}
