# Build only the X11 Classic UI against Debian's installed Fcitx libraries.
# Run in a fresh tree extracted by scripts/install-fcitx5-scale.sh.
VPATH := src/ui/classic
modules := $(shell pkg-config --variable=includedir Fcitx5Module)/fcitx-module
deps := Fcitx5Core Fcitx5Module fmt pangocairo gdk-pixbuf-2.0 cairo-xcb gio-unix-2.0 \
        xcb-aux xcb-icccm xcb-xinerama xcb-randr xcb-ewmh xcb-keysyms
objects := classicui.o window.o theme.o inputwindow.o plasmathemewatchdog.o \
           colorhelper.o xcbui.o xcbwindow.o xcbtraywindow.o xcbinputwindow.o \
           xcbmenu.o portalsettingmonitor.o

CPPFLAGS := -I. -Isrc/ui/classic -I$(modules)/xcb -I$(modules)/dbus \
            -I$(modules)/notificationitem -idirafter src/lib -DFCITX_XCB_EWMH \
            -D_FORTIFY_SOURCE=2 -DNDEBUG $(shell pkg-config --cflags $(deps))
CXXFLAGS := -std=c++17 -O2 -fPIC -fvisibility=hidden -fstack-protector-strong
LDLIBS := $(shell pkg-config --libs $(deps))

libclassicui.so: $(objects)
	$(CXX) -shared -Wl,-z,relro,-z,now,-z,defs -o $@ $^ $(LDLIBS)

xcbinputwindow.o: CPPFLAGS += -include desktop-scale.h
xcbinputwindow.o: desktop-scale.h

$(objects): config.h

config.h:
	pkg-config --exists --print-errors $(deps)
	printf '%s\n' '#pragma once' '#define ENABLE_X11 1' '#define ENABLE_DBUS 1' >$@
