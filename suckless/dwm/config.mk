# dwm version
VERSION = 6.8

# Customize below to fit your system

# paths
X11INC = /usr/X11R6/include
X11LIB = /usr/X11R6/lib

# Xinerama, comment if you don't want it
XINERAMALIBS  = -lXinerama
XINERAMAFLAGS = -DXINERAMA

# freetype
FREETYPELIBS = -lfontconfig -lXft
FREETYPEINC = /usr/include/freetype2
# OpenBSD (uncomment)
#FREETYPEINC = ${X11INC}/freetype2
#MANPREFIX = ${PREFIX}/man

# includes and libs
# "make dist" bundles the protocol header so the archive builds by itself.
LUMEN_INCLUDE = $(if $(wildcard include/picom/dwm-motion.h),include,../../picom/vendor/lumen/include)
INCS = -I${LUMEN_INCLUDE} -I${X11INC} -I${FREETYPEINC} $(shell pkg-config --cflags cairo-xlib)
LIBS = -L${X11LIB} -lX11 -lXext -lXrender -lX11-xcb -lxcb-composite -lxcb-damage -lxcb-render -lxcb -lcairo -lm ${XINERAMALIBS} ${FREETYPELIBS}

# flags
CPPFLAGS = -D_DEFAULT_SOURCE -D_BSD_SOURCE -D_XOPEN_SOURCE=700L -DVERSION=\"${VERSION}\" ${XINERAMAFLAGS}
#CFLAGS   = -g -std=c99 -pedantic -Wall -O0 ${INCS} ${CPPFLAGS}
CFLAGS   = -std=c99 -pedantic -Wall -Wno-deprecated-declarations -Os ${INCS} ${CPPFLAGS}
LDFLAGS  = ${LIBS}

# Solaris
#CFLAGS = -fast ${INCS} -DVERSION=\"${VERSION}\"
#LDFLAGS = ${LIBS}

# compiler and linker
CC = cc
