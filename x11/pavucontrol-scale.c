/* GTK4 has no GTK3_MODULES. This private GIO module is selected for
 * pavucontrol only. Resolve its existing GTK4 symbols at runtime so a child
 * process using GTK3 never loads a second GTK version. */
#include <gio/gio.h>
#include <gmodule.h>
#include <X11/Xatom.h>
#include <X11/Xlib.h>
#include <unistd.h>
#include <picom/dwm-motion.h>

static Atom motion;
static gpointer (*get_display)(void);
static gpointer (*lookup)(gpointer, Window);
static int (*get_scale)(gpointer);
static void (*set_scale)(gpointer, int);
static void (*push_trap)(gpointer);
static void (*pop_trap)(gpointer);

static gboolean
on_event(gpointer display, XEvent *ev, gpointer data)
{
    (void)data;
    if (ev->type != PropertyNotify || ev->xproperty.state != PropertyNewValue)
        return FALSE;
    Display *x = ev->xproperty.display;
    if (!motion)
        motion = XInternAtom(x, DWM_MOTION_ATOM, False);
    if (ev->xproperty.atom != motion)
        return FALSE;
    Window id = ev->xproperty.window;
    gpointer surface = lookup(display, id);
    if (!surface)
        return FALSE;

    Atom type;
    int format;
    unsigned long count, left;
    unsigned char *value = NULL;
    push_trap(display);
    int status = XGetWindowProperty(x, id, motion, 0, DWM_WORDS, False, XA_CARDINAL,
                                    &type, &format, &count, &left, &value);
    if (status == Success && format == 32 && count == DWM_WORDS && !left && value) {
        long *area = (long *)value;
        int scale = dwm_area_scale(area[DWM_WIDTH], area[DWM_HEIGHT]);
        if (!(area[DWM_FLAGS] & DWM_HIDDEN) && get_scale(surface) != scale)
            set_scale(display, scale);
    }
    pop_trap(display);
    XFree(value);
    return FALSE;
}

static gboolean
on_ready(gpointer unused)
{
    (void)unused;
    gpointer display = get_display();
    if (display && g_signal_lookup("xevent", G_OBJECT_TYPE(display)))
        g_signal_connect(display, "xevent", G_CALLBACK(on_event), NULL);
    return G_SOURCE_REMOVE;
}

G_MODULE_EXPORT const gchar *
g_module_check_init(GModule *self)
{
    const char *pid = g_getenv("DEBIAN_DESKTOP_SCALE_PID");
    if (!pid || g_ascii_strtoll(pid, NULL, 10) != getpid() ||
        g_strcmp0(g_get_prgname(), "pavucontrol"))
        return NULL;

    GModule *app = g_module_open(NULL, G_MODULE_BIND_LAZY);
    if (!app)
        return NULL;
    if (g_module_symbol(app, "gdk_display_get_default", (gpointer *)&get_display) &&
        g_module_symbol(app, "gdk_x11_surface_lookup_for_display", (gpointer *)&lookup) &&
        g_module_symbol(app, "gdk_surface_get_scale_factor", (gpointer *)&get_scale) &&
        g_module_symbol(app, "gdk_x11_display_set_surface_scale", (gpointer *)&set_scale) &&
        g_module_symbol(app, "gdk_x11_display_error_trap_push", (gpointer *)&push_trap) &&
        g_module_symbol(app, "gdk_x11_display_error_trap_pop_ignored", (gpointer *)&pop_trap)) {
        /* GIO releases its discovery reference before the main loop starts. */
        g_module_make_resident(self);
        g_idle_add(on_ready, NULL);
    }
    g_module_close(app);
    return NULL;
}

G_MODULE_EXPORT void g_io_module_load(GIOModule *module) { (void)module; }
G_MODULE_EXPORT void g_io_module_unload(GIOModule *module) { (void)module; }
