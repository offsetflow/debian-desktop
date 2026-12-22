/* X11 physical monitor queries and output notifications. Policy stays in
 * scale_policy.py and monitors.py. This program never changes video modes. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>
#include <xcb/randr.h>
#include "desktop-scale.h"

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
        int here = p->root_x >= m->x && p->root_x < m->x + m->width &&
                   p->root_y >= m->y && p->root_y < m->y + m->height;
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
    if (!watching && (argc != 2 || (strcmp(argv[1], "--scale") && strcmp(argv[1], "--outputs")))) {
        fputs("usage: desktop-randr --scale | --outputs | --watch HANDLER [ARG ...]\n", stderr);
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
    if (supported)
        result = watching ? watch(c, it.data->root, rr->first_event + XCB_RANDR_NOTIFY, argv + 2)
                          : query(c, it.data->root, !strcmp(argv[1], "--outputs"));
done:
    xcb_disconnect(c);
    if (result && watching)
        fputs("desktop-randr: cannot monitor RandR output events\n", stderr);
    return result;
}
