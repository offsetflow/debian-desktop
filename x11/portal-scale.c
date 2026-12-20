/* GTK3 module for the X11 portal. Keep GTK's normal file chooser and responses. */
#include <gtk/gtk.h>
#include <gdk/gdkx.h>
#include <X11/Xatom.h>
#include <picom/dwm-motion.h>

static GdkDisplay *hidpi_display;

/* The portal sets its foreign X11 parent only after showing a chooser.
 * Read the same physical work area dwm uses when placing the new dialog. */
static gboolean
workarea(GdkDisplay *display, GdkRectangle *area)
{
    Display *x = gdk_x11_display_get_xdisplay(display);
    Window root = DefaultRootWindow(x);
    Atom type;
    int format;
    unsigned long count, left;
    unsigned char *data = NULL;
    Window active = None;

    XGetWindowProperty(x, root, XInternAtom(x, "_NET_ACTIVE_WINDOW", False), 0, 1,
                       False, XA_WINDOW, &type, &format, &count, &left, &data);
    if (data && format == 32 && count == 1)
        active = *(Window *)data;
    XFree(data);
    if (active) {
        data = NULL;
        gdk_x11_display_error_trap_push(display);
        int status = XGetWindowProperty(x, active, XInternAtom(x, DWM_MOTION_ATOM, False),
                                        0, DWM_WORDS, False, XA_CARDINAL,
                                        &type, &format, &count, &left, &data);
        gdk_x11_display_error_trap_pop_ignored(display);
        if (status == Success && format == 32 && count == DWM_WORDS && !left && data) {
            long *p = (long *)data;
            *area = (GdkRectangle){p[DWM_X], p[DWM_Y], p[DWM_WIDTH], p[DWM_HEIGHT]};
            XFree(data);
            if (area->width > 0 && area->height > 0 &&
                area->width <= 32768 && area->height <= 32768 &&
                area->x >= 0 && area->x < 32768 && area->y >= 0 && area->y < 32768)
                return TRUE;
        } else {
            XFree(data);
        }
    }

    GdkDevice *pointer = gdk_seat_get_pointer(gdk_display_get_default_seat(display));
    int px, py;
    gdk_device_get_position(pointer, NULL, &px, &py);
    GdkMonitor *monitor = gdk_display_get_monitor_at_point(display, px, py);
    if (!monitor)
        return FALSE;
    gdk_monitor_get_workarea(monitor, area);
    return TRUE;
}

static void
place(GtkWindow *window, GdkRectangle *area)
{
    int scale = gtk_widget_get_scale_factor(GTK_WIDGET(window));
    int border = dwm_px(DWM_FRAME_PX, area->width, area->height);
    int w, h;
    gtk_window_get_size(window, &w, &h);
    /* GTK remembers the last logical size across displays. Bound an oversized
     * saved rectangle on first map only, leaving manual resizing to the user. */
    int width = MIN(w, MAX(1, (area->width - 2 * border) / scale));
    int height = MIN(h, MAX(1, (area->height - 2 * border) / scale));
    if (width != w || height != h)
        gtk_window_resize(window, width, height);
    gtk_window_move(window, (area->x + (area->width - width * scale) / 2 - border) / scale,
                    (area->y + (area->height - height * scale) / 2 - border) / scale);
}

static void
choose_screen(GtkWindow *window, GParamSpec *spec, gpointer data)
{
    GtkWindow *parent = gtk_window_get_transient_for(window);
    GdkDisplay *display = gdk_display_get_default();
    GdkRectangle area;
    (void)spec;
    (void)data;

    /* Nested confirmations already inherit their real GTK parent's screen. */
    if (!parent || gtk_widget_get_realized(GTK_WIDGET(parent)) ||
        g_object_get_data(G_OBJECT(window), "dwm-workarea") ||
        gtk_widget_get_realized(GTK_WIDGET(window)) || !GDK_IS_X11_DISPLAY(display) ||
        !workarea(display, &area))
        return;
    /* Window scaling is per GdkDisplay on X11. Give 2x dialogs a separate
     * connection so a simultaneous dialog on the other head stays at 1x. */
    int scale = dwm_area_scale(area.width, area.height);
    if (scale > 1) {
        if (!hidpi_display) {
            hidpi_display = gdk_display_open(gdk_display_get_name(display));
            if (!hidpi_display)
                return;
            gdk_x11_display_set_window_scale(hidpi_display, scale);
        }
        gtk_window_set_screen(window, gdk_display_get_default_screen(hidpi_display));
    }
    GdkRectangle *saved = g_new(GdkRectangle, 1);
    *saved = area;
    g_object_set_data_full(G_OBJECT(window), "dwm-workarea", saved, g_free);
    g_signal_connect(window, "realize", G_CALLBACK(place), saved);
}

static gboolean
on_add(GSignalInvocationHint *hint, guint n, const GValue *args, gpointer user_data)
{
    (void)hint;
    (void)n;
    (void)user_data;
    GtkWidget *widget = g_value_get_object(args);
    /* GTK builds the content before assigning the portal's invisible parent.
     * AppChooserDialog derives from GtkWindow, not GtkDialog. */
    if (GTK_IS_WINDOW(widget) && !g_object_get_data(G_OBJECT(widget), "dwm-portal-hook")) {
        g_object_set_data(G_OBJECT(widget), "dwm-portal-hook", GINT_TO_POINTER(1));
        g_signal_connect(widget, "notify::transient-for", G_CALLBACK(choose_screen), NULL);
    }
    return TRUE;
}

G_MODULE_EXPORT void
gtk_module_init(gint *argc, gchar ***argv)
{
    (void)argc;
    (void)argv;
    if (g_strcmp0(g_get_prgname(), "xdg-desktop-portal-gtk") ||
        g_strcmp0(g_getenv("XDG_CURRENT_DESKTOP"), "dwm") || g_getenv("GDK_SCALE"))
        return;
    g_type_class_ref(GTK_TYPE_CONTAINER);
    g_signal_add_emission_hook(g_signal_lookup("add", GTK_TYPE_CONTAINER), 0, on_add, NULL, NULL);
}
