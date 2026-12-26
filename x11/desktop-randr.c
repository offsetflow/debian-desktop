/* X11 physical monitor queries and output notifications. Policy stays in
 * scale_policy.py and monitors.py. This program never changes video modes. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>
#include <xcb/randr.h>
#include "desktop-scale.h"

static int contains(const xcb_randr_monitor_info_t *m, const xcb_query_pointer_reply_t *p)
{
    return p->root_x >= m->x && p->root_x < m->x + m->width &&
           p->root_y >= m->y && p->root_y < m->y + m->height;
}

static int query(xcb_connection_t *c, xcb_window_t root, int names)
{
    xcb_randr_get_monitors_cookie_t monitors = xcb_randr_get_monitors(c, root, 1);
    xcb_query_pointer_cookie_t pointer = xcb_query_pointer(c, root);
    xcb_randr_get_monitors_reply_t *list = xcb_randr_get_monitors_reply(c, monitors, NULL);
    xcb_query_pointer_reply_t *p = xcb_query_pointer_reply(c, pointer, NULL);
    int scale = 0, result = 1;

    if (!list || !p || !p->same_screen)
        goto done;
    for (xcb_randr_monitor_info_iterator_t it = xcb_randr_get_monitors_monitors_iterator(list);
         it.rem; xcb_randr_monitor_info_next(&it)) {
        const xcb_randr_monitor_info_t *m = it.data;
        int here = contains(m, p);
        if (!m->width || !m->height || (here && scale))
            goto done;
        if (here)
            scale = desktop_output_scale(m->width, m->height);
        if (!names)
            continue;
        xcb_get_atom_name_reply_t *atom = xcb_get_atom_name_reply(c, xcb_get_atom_name(c, m->name), NULL);
        if (!atom)
            goto done;
        const char *name = xcb_get_atom_name_name(atom);
        int len = xcb_get_atom_name_name_length(atom);
        if (!len || memchr(name, '\t', len) || memchr(name, '\n', len) || memchr(name, '\0', len)) {
            free(atom);
            goto done;
        }
        printf("%d\t%u\t%u\t%.*s\n", here, m->width, m->height, len, name);
        free(atom);
    }
    /* Leave gaps and ambiguous mirrored layouts to GDK's nearest-monitor rule. */
    if (scale) {
        if (!names)
            printf("%d\n", scale);
        result = 0;
    }
done:
    free(list);
    free(p);
    return result;
}

static int usable(const xcb_randr_monitor_info_t *m, const xcb_screen_t *s)
{
    /* A logical RandR monitor can have no physical output (e.g. Xvfb). */
    return m->name && m->nOutput <= 1 && m->width && m->height && m->x >= 0 && m->y >= 0 &&
           m->x + m->width <= s->width_in_pixels && m->y + m->height <= s->height_in_pixels;
}

static int idle_pointer(const xcb_query_pointer_reply_t *p, xcb_window_t root)
{
    const unsigned buttons = XCB_BUTTON_MASK_1 | XCB_BUTTON_MASK_2 | XCB_BUTTON_MASK_3 |
                             XCB_BUTTON_MASK_4 | XCB_BUTTON_MASK_5;
    return p->same_screen && p->root == root && !(p->mask & buttons);
}

static int focus_monitor(xcb_connection_t *c, const xcb_screen_t *s, const char *name, int report)
{
    size_t len = strlen(name);
    if (!len || len > UINT16_MAX)
        return 0;
    xcb_window_t root = s->root;
    xcb_intern_atom_cookie_t atom = xcb_intern_atom(c, 1, len, name);
    xcb_randr_get_monitors_cookie_t monitors = xcb_randr_get_monitors(c, root, 1);
    xcb_query_pointer_cookie_t pointer = xcb_query_pointer(c, root);
    xcb_intern_atom_reply_t *id = xcb_intern_atom_reply(c, atom, NULL);
    xcb_randr_get_monitors_reply_t *list = xcb_randr_get_monitors_reply(c, monitors, NULL);
    xcb_query_pointer_reply_t *p = xcb_query_pointer_reply(c, pointer, NULL);
    xcb_generic_error_t *err = NULL;
    int result = 0;
    if (!id || !list || !p || !id->atom || list->nMonitors != 2 || !idle_pointer(p, root))
        goto done;
    xcb_randr_monitor_info_iterator_t it = xcb_randr_get_monitors_monitors_iterator(list);
    const xcb_randr_monitor_info_t *a = it.data;
    xcb_randr_monitor_info_next(&it);
    const xcb_randr_monitor_info_t *b = it.data;
    if (!usable(a, s) || !usable(b, s) || a->name == b->name ||
        (a->x < b->x + b->width && b->x < a->x + a->width &&
         a->y < b->y + b->height && b->y < a->y + a->height))
        goto done;
    const xcb_randr_monitor_info_t *target = a->name == id->atom ? a : b;
    if (target->name != id->atom)
        goto done;
    if (!contains(target, p)) {
        int x = target->x + target->width / 2, y = target->y + target->height / 2;
        if (x > INT16_MAX || y > INT16_MAX)
            goto done;
        /* Only move if the user has not moved since the query. */
        xcb_void_cookie_t warp = xcb_warp_pointer_checked(c, root, root,
            p->root_x, p->root_y, 1, 1, x, y);
        free(p);
        p = xcb_query_pointer_reply(c, xcb_query_pointer(c, root), NULL);
        err = xcb_request_check(c, warp);
        if (err || !p || !idle_pointer(p, root) || p->root_x != x || p->root_y != y)
            goto done;
    }
    /* A root-to-root warp may generate no crossing, even on a different monitor.
     * dwm checks the live pointer and keeps the target's current tag set. */
    _Static_assert(sizeof(xcb_enter_notify_event_t) == 32, "X11 event wire size");
    xcb_enter_notify_event_t enter = {
        .response_type = XCB_ENTER_NOTIFY, .detail = XCB_NOTIFY_DETAIL_NONLINEAR,
        .root = root, .event = root, .child = p->child, .state = p->mask,
        .root_x = p->root_x, .root_y = p->root_y, .event_x = p->root_x, .event_y = p->root_y,
        .mode = XCB_NOTIFY_MODE_NORMAL, .same_screen_focus = 2 /* ELFlagSameScreen */
    };
    err = xcb_request_check(c, xcb_send_event_checked(c, 0, root,
        XCB_EVENT_MASK_ENTER_WINDOW, (const char *)&enter));
    /* A skipped handoff must not produce an indicator. Use the same RandR
     * snapshot for the overlay bounds, including custom logical monitors. */
    if (report && !err && !xcb_connection_has_error(c))
        printf("%d %d %u %u %d\n", target->x, target->y, target->width, target->height,
               desktop_output_scale(target->width, target->height));
done:
    result = err || !id || !list || !p || xcb_connection_has_error(c);
    free(err);
    free(id);
    free(list);
    free(p);
    return result;
}

static void changed(char **handler)
{
    pid_t pid = fork();
    if (!pid) {
        execv(handler[0], handler);
        perror("desktop-randr: display handler");
        _exit(127);
    }
    if (pid < 0) {
        perror("desktop-randr: fork");
        return;
    }
    int status;
    while (waitpid(pid, &status, 0) < 0) {
        if (errno != EINTR) {
            perror("desktop-randr: waitpid");
            return;
        }
    }
    if (!WIFEXITED(status) || WEXITSTATUS(status))
        fputs("desktop-randr: display refresh failed\n", stderr);
}

static int watch(xcb_connection_t *c, xcb_window_t root, int event_type, char **handler)
{
    xcb_generic_error_t *err = xcb_request_check(c,
        xcb_randr_select_input_checked(c, root, XCB_RANDR_NOTIFY_MASK_OUTPUT_CHANGE));
    if (err) {
        free(err);
        return 1;
    }
    struct pollfd fd = { .fd = xcb_get_file_descriptor(c), .events = POLLIN };
    int pending = 0;
    for (;;) {
        xcb_generic_event_t *event;
        while ((event = xcb_poll_for_event(c))) {
            if (event->response_type == event_type &&
                ((xcb_randr_notify_event_t *)event)->subCode == XCB_RANDR_NOTIFY_OUTPUT_CHANGE)
                pending = 1;
            free(event);
        }
        if (xcb_connection_has_error(c))
            return 0;
        /* Block indefinitely when idle. Coalesce a connector's mode-list burst. */
        int n = poll(&fd, 1, pending ? 450 : -1);
        if (n < 0 && errno != EINTR)
            return 1;
        if (n == 0) {
            pending = 0;
            changed(handler);
        }
    }
}

int main(int argc, char **argv)
{
    int watching = argc >= 3 && !strcmp(argv[1], "--watch");
    int focusing = (argc == 3 || (argc == 4 && !strcmp(argv[3], "--report"))) &&
                   !strcmp(argv[1], "--focus-monitor");
    int querying = argc == 2 && (!strcmp(argv[1], "--scale") || !strcmp(argv[1], "--outputs"));
    if (!watching && !focusing && !querying) {
        fputs("usage: desktop-randr --scale | --outputs | --focus-monitor NAME [--report] | --watch HANDLER [ARG ...]\n", stderr);
        return 2;
    }
    int number, result = 1;
    xcb_connection_t *c = xcb_connect(NULL, &number);
    if (xcb_connection_has_error(c))
        goto done;
    xcb_screen_iterator_t it = xcb_setup_roots_iterator(xcb_get_setup(c));
    while (it.rem && number-- > 0)
        xcb_screen_next(&it);
    const xcb_query_extension_reply_t *rr = xcb_get_extension_data(c, &xcb_randr_id);
    if (!it.rem || !rr || !rr->present)
        goto done;
    xcb_randr_query_version_reply_t *v = xcb_randr_query_version_reply(c,
        xcb_randr_query_version(c, 1, 5), NULL);
    int supported = v && v->major_version == 1 && v->minor_version >= (watching ? 2u : 5u);
    free(v);
    if (supported && focusing)
        result = focus_monitor(c, it.data, argv[2], argc == 4);
    else if (supported)
        result = watching ? watch(c, it.data->root, rr->first_event + XCB_RANDR_NOTIFY, argv + 2)
                          : query(c, it.data->root, !strcmp(argv[1], "--outputs"));
done:
    xcb_disconnect(c);
    if (result && watching)
        fputs("desktop-randr: cannot monitor RandR output events\n", stderr);
    return result;
}
