/* Minimal XCB bridge for dwm and Polybar. Use an independent connection so
 * event selection and grabs cannot replace GTK's or the WM's subscriptions. */
#include "panel.h"
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <xcb/xcb.h>
#include <xcb/composite.h>
#include <xcb/xcb_renderutil.h>

static xcb_connection_t *c;
static xcb_screen_t *scr;
static xcb_window_t root, bar;
static uint8_t esc_key;
static uint32_t registered;

enum { CLIENTS, CURRENT, VIEWPORT, NAMES, CLASS, WM_CHECK, WM_NAME, MUSIC,
       READY, CLIENT_INFO, SWAP, FLOAT_BARS, WM_PID, HUB, ACTIVE, MOTION,
       WALLPAPER, ACCENT, AWAKE, NUMBER };
static const char *const props[NUMBER] = {
    "_NET_CLIENT_LIST", "_NET_CURRENT_DESKTOP", "_NET_DESKTOP_VIEWPORT",
    "_NET_DESKTOP_NAMES", "WM_CLASS", "_NET_SUPPORTING_WM_CHECK", "_NET_WM_NAME",
    "_DWM_LUMEN_MUSIC", "_DWM_LUMEN_DETAILS", DWM_CLIENT_INFO, DWM_SWAP,
    DWM_FLOAT_BARS, "_NET_WM_PID", "_DWM_LUMEN_HUB",
    "_NET_ACTIVE_WINDOW", "_DWM_LUMEN_V1", "_XROOTPMAP_ID", "_DWM_LUMEN_ACCENT",
    "_DWM_LUMEN_KEEP_AWAKE"
};
static xcb_atom_t atoms[NUMBER];

static int failed(xcb_void_cookie_t request) {
    xcb_generic_error_t *err = xcb_request_check(c, request);
    if (!err) return 0;
    free(err);
    return 1;
}

int panel_open(uint32_t win, int esc) {
    int screen;
    c = xcb_connect(NULL, &screen);
    if (!c || xcb_connection_has_error(c)) return -1;
    xcb_screen_iterator_t it = xcb_setup_roots_iterator(xcb_get_setup(c));
    while (screen--) xcb_screen_next(&it);
    scr = it.data;
    root = scr->root;
    bar = win;
    esc_key = esc;
    xcb_intern_atom_cookie_t requests[NUMBER];
    for (int i = 0; i < NUMBER; ++i)
        requests[i] = xcb_intern_atom(c, 0, strlen(props[i]), props[i]);
    for (int i = 0; i < NUMBER; ++i) {
        xcb_intern_atom_reply_t *a = xcb_intern_atom_reply(c, requests[i], NULL);
        if (!a) return -1;
        atoms[i] = a->atom;
        free(a);
    }
    xcb_composite_query_version_reply_t *comp = xcb_composite_query_version_reply(
        c, xcb_composite_query_version(c, 0, 4), NULL);
    if (!comp) return -1;
    free(comp);
    uint32_t mask = XCB_EVENT_MASK_SUBSTRUCTURE_NOTIFY | XCB_EVENT_MASK_PROPERTY_CHANGE;
    if (failed(xcb_change_window_attributes_checked(c, root, XCB_CW_EVENT_MASK, &mask)))
        return -1;
    mask = XCB_EVENT_MASK_POINTER_MOTION | XCB_EVENT_MASK_ENTER_WINDOW | XCB_EVENT_MASK_LEAVE_WINDOW;
    if (failed(xcb_change_window_attributes_checked(c, bar, XCB_CW_EVENT_MASK, &mask)))
        return -1;
    return xcb_get_file_descriptor(c);
}

static const int locks[] = {0, XCB_MOD_MASK_LOCK, XCB_MOD_MASK_2, XCB_MOD_MASK_LOCK|XCB_MOD_MASK_2};

int panel_shortcut(int code) {
    if (code <= 0 || code > 255) return 0;
    for (int i = 0; i < 4; ++i) {
        if (failed(xcb_grab_key_checked(c, 0, root, XCB_MOD_MASK_4 | locks[i], code,
                                        XCB_GRAB_MODE_ASYNC, XCB_GRAB_MODE_ASYNC))) {
            while (i--) xcb_ungrab_key(c, code, root, XCB_MOD_MASK_4 | locks[i]);
            xcb_flush(c);
            return 0;
        }
    }
    return 1;
}

int panel_grab(void) {
    for (int i = 0; i < 4; ++i) {
        if (failed(xcb_grab_button_checked(c, 0, root,
            XCB_EVENT_MASK_BUTTON_PRESS | XCB_EVENT_MASK_BUTTON_RELEASE | XCB_EVENT_MASK_POINTER_MOTION,
            XCB_GRAB_MODE_SYNC, XCB_GRAB_MODE_ASYNC, XCB_NONE, XCB_NONE, XCB_BUTTON_INDEX_1,
            XCB_MOD_MASK_1 | XCB_MOD_MASK_SHIFT | locks[i]))) return 0;
    }
    return 1;
}

void panel_ready(uint32_t pid) {
    registered = pid;
    xcb_change_property(c, XCB_PROP_MODE_REPLACE, bar, atoms[READY], XCB_ATOM_CARDINAL, 32, 1, &pid);
    xcb_flush(c);
}

/* The WM check window survives bar replacements, but not a new dwm login. */
void panel_keep_awake(uint32_t check, int enabled) {
    uint32_t value = 1;
    if (enabled)
        xcb_change_property(c, XCB_PROP_MODE_REPLACE, check, atoms[AWAKE],
                            XCB_ATOM_CARDINAL, 32, 1, &value);
    else
        xcb_delete_property(c, check, atoms[AWAKE]);
    xcb_flush(c);
}

void panel_close(void) {
    if (!c) return;
    if (registered) xcb_delete_property(c, bar, atoms[READY]);
    xcb_flush(c);
    xcb_render_util_disconnect(c);
    xcb_disconnect(c);
    registered = 0;
    c = NULL;
}

int panel_begin(int accepted) {
    /* Off-monitor clicks and unsupported layouts go back to their original client. */
    xcb_allow_events(c, accepted ? XCB_ALLOW_ASYNC_POINTER : XCB_ALLOW_REPLAY_POINTER, XCB_CURRENT_TIME);
    if (accepted && failed(xcb_grab_key_checked(c, 0, root, XCB_MOD_MASK_ANY,
                        esc_key, XCB_GRAB_MODE_ASYNC, XCB_GRAB_MODE_ASYNC))) {
        xcb_ungrab_pointer(c, XCB_CURRENT_TIME);
        xcb_flush(c);
        return 0;
    }
    xcb_flush(c);
    return accepted;
}

void panel_end(void) {
    xcb_ungrab_pointer(c, XCB_CURRENT_TIME);
    xcb_ungrab_key(c, esc_key, root, XCB_MOD_MASK_ANY);
    xcb_flush(c);
}

int panel_property(uint32_t win, int prop, void *dst, int size) {
    if (prop < 0 || prop >= NUMBER || size <= 0) return 0;
    xcb_get_property_reply_t *r = xcb_get_property_reply(c, xcb_get_property(
        c, 0, win ? win : root, atoms[prop], XCB_GET_PROPERTY_TYPE_ANY, 0, (size+3)/4), NULL);
    if (!r) return 0;
    int n = xcb_get_property_value_length(r);
    if (n > 0 && n <= size && !r->bytes_after)
        memcpy(dst, xcb_get_property_value(r), n);
    else n = 0;
    free(r);
    return n;
}

static void frame_values(const xcb_get_geometry_reply_t *g, int *out) {
    out[0] = g->x; out[1] = g->y;
    out[2] = g->width + g->border_width*2; out[3] = g->height + g->border_width*2;
    out[4] = g->border_width;
}

int panel_frame(uint32_t win, int *out) {
    xcb_get_geometry_reply_t *g = xcb_get_geometry_reply(c, xcb_get_geometry(c, win), NULL);
    if (!g) return 0;
    frame_values(g, out);
    free(g);
    return 1;
}

/* Matches Client in bridge.py. Use the existing six-word dwm protocol. */
struct client_record {
    uint32_t win, info[DWM_INFO_WORDS];
    int frame[5];
};

int panel_clients(const uint32_t *ids, int count, struct client_record *out) {
    if (!count) return 0;
    struct request {
        xcb_get_property_cookie_t info;
        xcb_get_geometry_cookie_t geometry;
    } *requests = calloc((size_t)count, sizeof(*requests));
    if (!requests) return -1;

    for (int i = 0; i < count; i++) {
        requests[i].info = xcb_get_property(c, 0, ids[i], atoms[CLIENT_INFO],
                                            XCB_ATOM_CARDINAL, 0, DWM_INFO_WORDS);
        requests[i].geometry = xcb_get_geometry(c, ids[i]);
    }
    /* Reading the first reply flushes every request. Drain both replies even
     * if a stale XID disappeared between the root list and this batch. */
    int kept = 0;
    for (int i = 0; i < count; i++) {
        xcb_get_property_reply_t *r = xcb_get_property_reply(c, requests[i].info, NULL);
        xcb_get_geometry_reply_t *g = xcb_get_geometry_reply(c, requests[i].geometry, NULL);
        if (r && g && r->type == XCB_ATOM_CARDINAL && r->format == 32 &&
            !r->bytes_after && r->value_len == DWM_INFO_WORDS) {
            out[kept].win = ids[i];
            memcpy(out[kept].info, xcb_get_property_value(r), sizeof(out[kept].info));
            frame_values(g, out[kept].frame);
            kept++;
        }
        free(r);
        free(g);
    }
    free(requests);
    return kept;
}

typedef struct { uint32_t win; int x, y, state; } Event;

int panel_next(Event *event) {
    for (xcb_generic_event_t *e; (e = xcb_poll_for_event(c)); free(e)) {
        int kind = 0;
        uint8_t t = e->response_type & 0x7f;
        *event = (Event){0};
        if (t == XCB_PROPERTY_NOTIFY) {
            xcb_property_notify_event_t *p = (void *)e;
            if ((p->atom == atoms[MUSIC] || p->atom == atoms[HUB]) &&
                p->state == XCB_PROPERTY_NEW_VALUE) {
                xcb_delete_property(c, root, p->atom);
                xcb_flush(c);
                kind = p->atom == atoms[MUSIC] ? 'P' : 'K';
            } else if (p->atom == atoms[CLIENTS] || p->atom == atoms[NAMES] ||
                       p->atom == atoms[CURRENT] || p->atom == atoms[VIEWPORT]) {
                kind = p->atom == atoms[CLIENTS] ? 'R' : 'W';
            } else if (p->atom == atoms[FLOAT_BARS]) kind = 'F';
            else if (p->atom == atoms[ACTIVE]) kind = 'A';
            else if (p->atom == atoms[WALLPAPER]) kind = 'I';
            else if (p->atom == atoms[WM_CHECK]) kind = 'Q';
        } else if (t == XCB_MAP_NOTIFY || t == XCB_UNMAP_NOTIFY ||
                   t == XCB_DESTROY_NOTIFY || t == XCB_CONFIGURE_NOTIFY) {
            /* All four event layouts begin with event, window. */
            event->win = ((xcb_map_notify_event_t *)e)->window;
            kind = t == XCB_MAP_NOTIFY ? 'M' : t == XCB_CONFIGURE_NOTIFY ? 'C' : 'U';
            if (t == XCB_DESTROY_NOTIFY && event->win == bar) kind = 'Q';
        } else if (t == XCB_LEAVE_NOTIFY) {
            kind = 'L';
        } else if (e->response_type == XCB_KEY_PRESS) {
            xcb_key_press_event_t *key = (void *)e;
            if (key->detail == esc_key) kind = 'E';
            else if (key->state & XCB_MOD_MASK_4) {
                /* Finish the passive grab before GTK takes input on its own connection. */
                if (!failed(xcb_ungrab_keyboard_checked(c, key->time))) {
                    event->state = key->detail;
                    kind = 'K';
                }
            }
        } else if (!(e->response_type & 0x80) && (t == XCB_BUTTON_PRESS || t == XCB_BUTTON_RELEASE ||
                   t == XCB_MOTION_NOTIFY || t == XCB_ENTER_NOTIFY)) {
            xcb_motion_notify_event_t *m = (void *)e;
            event->x = m->root_x; event->y = m->root_y;
            event->state = m->state; event->win = m->child;
            kind = m->event == bar ? 'H' : t == XCB_BUTTON_PRESS ? 'B' :
                   t == XCB_BUTTON_RELEASE ? 'D' : 'T';
        }
        if (kind) { free(e); return kind; }
    }
    return xcb_connection_has_error(c) ? 'Q' : 0;
}

/* The WM validates visibility, layout and monitor before doing one arrange. */
void panel_swap(uint32_t source, uint32_t destination) {
    xcb_client_message_event_t e = {.response_type=XCB_CLIENT_MESSAGE, .format=32,
        .window=root, .type=atoms[SWAP], .data.data32={source, destination}};
    xcb_send_event(c, 0, root, XCB_EVENT_MASK_SUBSTRUCTURE_REDIRECT, (const char *)&e);
    xcb_flush(c);
}

void panel_switch(uint32_t desktop) {
    xcb_client_message_event_t e = {.response_type=XCB_CLIENT_MESSAGE, .format=32,
        .window=root, .type=atoms[CURRENT], .data.data32={desktop, XCB_CURRENT_TIME}};
    xcb_send_event(c, 0, root, XCB_EVENT_MASK_SUBSTRUCTURE_REDIRECT, (const char *)&e);
    xcb_flush(c);
}

/* Read one row of the panel itself, not the desktop underneath it. */
int panel_underline(uint32_t target, int width, int y, int *span) {
    if (width < 1 || width > 16384 || y < 0) return 0;
    xcb_get_image_reply_t *img = xcb_get_image_reply(c, xcb_get_image(c,
        XCB_IMAGE_FORMAT_Z_PIXMAP, target, 0, y, width, 1, UINT32_MAX), NULL);
    if (!img) return 0;
    int found = 0;
    if (xcb_get_image_data_length(img) >= width*4) {
        uint32_t *px = (uint32_t *)xcb_get_image_data(img);
        for (int i = 0; i < width; i++) {
            if ((px[i] & 0xffffff) == 0x0a84ff) {
                if (!found) span[0] = i;
                found = 1; span[1] = i+1;
            } else if (found) break;
        }
    }
    free(img);
    return found;
}

/* Scale on the server. Only a small RGB thumbnail crosses the X connection. */
static int thumbnail(xcb_pixmap_t in, xcb_render_pictformat_t src_format,
                     xcb_render_pictformat_t dst_format, int x, int y, int w, int h,
                     int width, int height, void *pixels, int owned) {
    uint32_t out = xcb_generate_id(c);
    xcb_create_pixmap(c, scr->root_depth, out, root, width, height);
    uint32_t src = xcb_generate_id(c), dst = xcb_generate_id(c);
    xcb_render_create_picture(c, src, in, src_format, 0, NULL);
    if (owned) xcb_free_pixmap(c, in);
    xcb_render_create_picture(c, dst, out, dst_format, 0, NULL);
    xcb_rectangle_t rect = {0, 0, width, height};
    xcb_render_color_t matte = {0x1727, 0x2535, 0x3848, 0xffff};
    xcb_render_fill_rectangles(c, XCB_RENDER_PICT_OP_SRC, dst, matte, 1, &rect);
    xcb_render_transform_t scale = {
        (int32_t)(w*65536.0/width), 0, x*65536,
        0, (int32_t)(h*65536.0/height), y*65536,
        0, 0, 65536};
    xcb_render_set_picture_transform(c, src, scale);
    xcb_render_set_picture_filter(c, src, 8, "bilinear", 0, NULL);
    xcb_render_composite(c, XCB_RENDER_PICT_OP_OVER, src, XCB_NONE, dst,
                         0, 0, 0, 0, 0, 0, width, height);
    xcb_render_free_picture(c, src);
    xcb_render_free_picture(c, dst);
    xcb_get_image_reply_t *img = xcb_get_image_reply(c, xcb_get_image(c,
        XCB_IMAGE_FORMAT_Z_PIXMAP, out, 0, 0, width, height, UINT32_MAX), NULL);
    xcb_free_pixmap(c, out);
    xcb_flush(c);
    if (!img) return 0;
    int size = width * height * 4;
    int ok = xcb_get_image_data_length(img) == size;
    if (ok) memcpy(pixels, xcb_get_image_data(img), size);
    free(img);
    return ok;
}

int panel_image(uint32_t win, int width, int height, void *pixels) {
    if (width <= 0 || height <= 0 || width > 720 || height > 480 || scr->root_depth != 24)
        return 0;
    int box[5];
    if (!panel_frame(win, box)) return 0;
    xcb_get_window_attributes_reply_t *a = xcb_get_window_attributes_reply(
        c, xcb_get_window_attributes(c, win), NULL);
    if (!a) return 0;
    const xcb_render_query_pict_formats_reply_t *fmt = xcb_render_util_query_formats(c);
    const xcb_render_pictvisual_t *src_fmt = fmt ? xcb_render_util_find_visual_format(fmt, a->visual) : NULL;
    const xcb_render_pictvisual_t *dst_fmt = fmt ? xcb_render_util_find_visual_format(fmt, scr->root_visual) : NULL;
    int valid = !a->override_redirect && a->map_state == XCB_MAP_STATE_VIEWABLE && src_fmt && dst_fmt;
    free(a);
    if (!valid) return 0;
    uint32_t in = xcb_generate_id(c);
    if (failed(xcb_composite_name_window_pixmap_checked(c, win, in))) return 0;
    int border = box[4];
    return thumbnail(in, src_fmt->format, dst_fmt->format, border, border,
                     box[2]-2*border, box[3]-2*border, width, height, pixels, 1);
}

/* Only feh's static backing pixmap, never a screenshot of the root or a client. */
int panel_wallpaper(int x, int y, int w, int h, int width, int height, void *pixels) {
    if (scr->root_depth != 24 || x < 0 || y < 0 || x > 32767 || y > 32767 ||
        w < 1 || h < 1 || w > 32767 || h > 32767 ||
        width < 1 || height < 1 || width > 128 || height > 128) return 0;
    xcb_get_property_reply_t *r = xcb_get_property_reply(c, xcb_get_property(
        c, 0, root, atoms[WALLPAPER], XCB_ATOM_PIXMAP, 0, 1), NULL);
    xcb_pixmap_t in = XCB_NONE;
    if (r && r->type == XCB_ATOM_PIXMAP && r->format == 32 && r->value_len == 1 && !r->bytes_after)
        memcpy(&in, xcb_get_property_value(r), sizeof(in));
    free(r);
    if (!in || in == root) return 0;
    xcb_get_window_attributes_cookie_t attrs = xcb_get_window_attributes(c, in);
    xcb_get_geometry_cookie_t geo = xcb_get_geometry(c, in);
    xcb_get_window_attributes_reply_t *a = xcb_get_window_attributes_reply(c, attrs, NULL);
    xcb_get_geometry_reply_t *g = xcb_get_geometry_reply(c, geo, NULL);
    int valid = !a && g && g->depth == scr->root_depth && g->root == root &&
                g->width >= x+w && g->height >= y+h;
    free(a);
    free(g);
    if (!valid) return 0;
    const xcb_render_query_pict_formats_reply_t *fmt = xcb_render_util_query_formats(c);
    const xcb_render_pictvisual_t *visual = fmt ? xcb_render_util_find_visual_format(fmt, scr->root_visual) : NULL;
    return visual && thumbnail(in, visual->format, visual->format, x, y, w, h, width, height, pixels, 0);
}

void panel_accent(const char *color) {
    if (color)
        xcb_change_property(c, XCB_PROP_MODE_REPLACE, root, atoms[ACCENT],
                            XCB_ATOM_STRING, 8, 7, color);
    else
        xcb_delete_property(c, root, atoms[ACCENT]);
    xcb_flush(c);
}
