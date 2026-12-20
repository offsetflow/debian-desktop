/* Chromium reconstructs physical bounds by multiplying each GDK monitor's
 * logical rectangle (including its origin) by its scale. On X11 GTK3 normally
 * reports the same scale for all monitors. Leave GdkWindow and Xft alone. */
#include <gtk/gtk.h>
#include <gdk/gdkx.h>
#include <unistd.h>

/* GTK 3.24.49 gdk/gdkmonitorprivate.h. The two properties are read-only in
 * GTK3. Restrict this adapter to the checked layout and the launcher process. */
struct _GdkMonitor {
    GObject parent;
    GdkDisplay *display;
    char *manufacturer, *model, *connector;
    GdkRectangle geometry;
    int width_mm, height_mm, scale_factor, refresh_rate;
    GdkSubpixelLayout subpixel_layout;
};

G_MODULE_EXPORT int
chromium_scale_supported(void)
{
    GTypeQuery type;
    g_type_query(GDK_TYPE_MONITOR, &type);
    return gtk_get_major_version() == 3 && gtk_get_minor_version() == 24 &&
           gtk_get_micro_version() == 49 && type.instance_size == sizeof(GdkMonitor);
}

static void
update_monitors(GdkScreen *screen, gpointer unused)
{
    GdkDisplay *display = gdk_screen_get_display(screen);
    (void)unused;
    for (int i = 0; i < gdk_display_get_n_monitors(display); i++) {
        GdkMonitor *m = gdk_display_get_monitor(display, i);
        GdkRectangle r;
        gdk_monitor_get_geometry(m, &r);
        if (gdk_monitor_get_scale_factor(m) != 1 ||
            desktop_output_scale(r.width, r.height) == 1 ||
            m->display != display || !gdk_rectangle_equal(&m->geometry, &r) ||
            m->width_mm != gdk_monitor_get_width_mm(m) ||
            m->height_mm != gdk_monitor_get_height_mm(m) || m->scale_factor != 1)
            continue;

        /* RandR restores native pixels before monitors-changed. Chromium
         * listens to the individual monitor properties on reconnect. */
        m->geometry = (GdkRectangle){r.x / 2, r.y / 2, r.width / 2, r.height / 2};
        m->scale_factor = 2;
        g_object_notify(G_OBJECT(m), "scale-factor");
        g_object_notify(G_OBJECT(m), "geometry");
    }
}

G_MODULE_EXPORT void
gtk_module_init(gint *argc, gchar ***argv)
{
    (void)argc;
    (void)argv;
    const char *pid = g_getenv("DEBIAN_DESKTOP_SCALE_PID");
    if (!pid || g_ascii_strtoll(pid, NULL, 10) != getpid() ||
        g_getenv("GDK_SCALE") || !chromium_scale_supported())
        return;
    GdkScreen *screen = gdk_screen_get_default();
    if (!screen || !GDK_IS_X11_SCREEN(screen))
        return;
    update_monitors(screen, NULL);
    g_signal_connect(screen, "monitors-changed", G_CALLBACK(update_monitors), NULL);
}
