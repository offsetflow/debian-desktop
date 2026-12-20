/* The WM publishes the target work area even for floating and fullscreen
 * clients. Follow it without polling the pointer or changing session DPI. */
#include <gtk/gtk.h>
#include <gdk/gdkx.h>
#include <X11/Xatom.h>
#include <unistd.h>
#include <picom/dwm-motion.h>

static Atom motion;

static void
rescale(GdkDisplay *display, GtkWidget *widget, Window id, const long *area)
{
    if ((area[DWM_FLAGS] & DWM_HIDDEN) || area[DWM_WIDTH] <= 0 || area[DWM_HEIGHT] <= 0)
        return;
    int scale = dwm_area_scale(area[DWM_WIDTH], area[DWM_HEIGHT]);
    if (scale == gtk_widget_get_scale_factor(widget))
        return;

    /* GTK resizes to preserve the old logical size. dwm ignores that request
     * when tiled. For floats restore the WM's physical rectangle, including
     * FlClash's 4K rule. dwm expects monitor-relative X on this top-aligned pair. */
    Display *x = gdk_x11_display_get_xdisplay(display);
    XWindowAttributes a;
    gboolean floating = area[DWM_KIND] == DWM_FLOAT && XGetWindowAttributes(x, id, &a);
    gdk_x11_display_set_window_scale(display, scale);
    if (floating)
        XMoveResizeWindow(x, id, a.x - area[DWM_X], a.y, a.width, a.height);
    gtk_widget_queue_resize(widget);
}

static GdkFilterReturn
on_property(GdkXEvent *raw, GdkEvent *event, gpointer data)
{
    XEvent *ev = raw;
    (void)event;
    (void)data;
    if (ev->type != PropertyNotify || ev->xproperty.atom != motion ||
        ev->xproperty.state != PropertyNewValue)
        return GDK_FILTER_CONTINUE;

    Display *x = ev->xproperty.display;
    Window id = ev->xproperty.window;
    GdkDisplay *display = gdk_x11_lookup_xdisplay(x);
    GdkWindow *window = display ? gdk_x11_window_lookup_for_display(display, id) : NULL;
    gpointer widget = NULL;
    if (window)
        gdk_window_get_user_data(window, &widget);
    if (!GTK_IS_WINDOW(widget) || gtk_window_get_transient_for(widget) ||
        GTK_IS_DIALOG(widget) || gtk_widget_in_destruction(widget))
        return GDK_FILTER_CONTINUE;

    Atom type;
    int format;
    unsigned long count, left;
    unsigned char *value = NULL;
    gdk_x11_display_error_trap_push(display);
    int status = XGetWindowProperty(x, id, motion, 0, DWM_WORDS, False, XA_CARDINAL,
                                    &type, &format, &count, &left, &value);
    if (status == Success && format == 32 && count == DWM_WORDS && !left && value)
        rescale(display, widget, id, (long *)value);
    gdk_x11_display_error_trap_pop_ignored(display);
    XFree(value);
    return GDK_FILTER_CONTINUE;
}

static gboolean
close_display(gpointer display)
{
    gdk_display_close(display);
    return G_SOURCE_REMOVE;
}

static void
on_destroy(GtkWidget *widget, gpointer display)
{
    (void)widget;
    g_idle_add(close_display, display);
}

/* Thunar shares one process across windows. Give each file browser its own
 * scale before realization, without changing the XID when moving it later. */
static gboolean
on_style(GSignalInvocationHint *hint, guint count, const GValue *args, gpointer data)
{
    GtkWidget *widget = g_value_get_object(args);
    (void)hint;
    (void)count;
    (void)data;
    if (strcmp(G_OBJECT_TYPE_NAME(widget), "ThunarWindow") ||
        gtk_widget_get_realized(widget) || g_object_get_data(G_OBJECT(widget), "dwm-display"))
        return TRUE;

    GdkDisplay *original = gdk_display_get_default();
    GdkDisplay *display = gdk_display_open(gdk_display_get_name(original));
    if (!display)
        return TRUE;
    g_object_set_data(G_OBJECT(widget), "dwm-display", display);
    /* Thunar chooses the visual from the default display in screen-changed. */
    GdkDisplayManager *manager = gdk_display_manager_get();
    gdk_display_manager_set_default_display(manager, display);
    gtk_window_set_screen(GTK_WINDOW(widget), gdk_display_get_default_screen(display));
    gdk_display_manager_set_default_display(manager, original);
    g_signal_connect(widget, "destroy", G_CALLBACK(on_destroy), display);
    return TRUE;
}

G_MODULE_EXPORT void
gtk_module_init(gint *argc, gchar ***argv)
{
    (void)argc;
    (void)argv;
    const char *pid = g_getenv("DEBIAN_DESKTOP_SCALE_PID");
    if (!pid || !GDK_IS_X11_DISPLAY(gdk_display_get_default()))
        return;
    /* Eclipse can host SWT in the launcher or its direct Java child. */
    char *suffix;
    gint64 launcher = g_ascii_strtoll(pid, &suffix, 10);
    if (launcher != getpid() && (launcher != getppid() || strcmp(suffix, ":swt")))
        return;
    motion = gdk_x11_get_xatom_by_name(DWM_MOTION_ATOM);
    if (g_get_prgname() && !g_ascii_strcasecmp(g_get_prgname(), "thunar")) {
        g_type_class_ref(GTK_TYPE_WIDGET);
        g_signal_add_emission_hook(g_signal_lookup("style-updated", GTK_TYPE_WIDGET),
                                   0, on_style, NULL, NULL);
    }
    gdk_window_add_filter(NULL, on_property, NULL);
}
