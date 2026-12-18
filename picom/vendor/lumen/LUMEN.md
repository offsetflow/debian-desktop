# picom, as Lumen's compositor

This is picom v12.5 (https://github.com/yshui/picom, tag `v12.5`), built and
installed with Lumen as `lumen-compositor`. It reads picom's configuration
(`~/.config/picom/picom.conf`) and takes picom's options. What Lumen changed:

- **Several monitors on NVIDIA.** The driver flips every monitor at the pace of
  the first one, so a 75 Hz monitor beside a 60 Hz one showed 60 frames a second
  and dragged windows juddered. On NVIDIA with several monitors it now syncs to
  the fastest one (`__GL_SYNC_DISPLAY_DEVICE`, unless set already), paces frames
  by the Present extension on a window over that monitor, and finds it again
  when the monitors change (`src/backend/driver.c`, `src/picom.c`). Run
  `nvidia-settings -a AllowFlipping=0` too, or the driver keeps flipping at the
  first monitor's pace.
- **Minimizing and closing.** A window manager unmaps a frame before destroying
  it, and marks a minimized window `_NET_WM_STATE_HIDDEN` just before unmapping
  it. The rules of a window that was just unmapped are matched again before its
  animation is chosen, so a rule on `_NET_WM_STATE@[*] = '_NET_WM_STATE_HIDDEN'`
  tells minimizing from closing; and a window already playing its "hide" or
  "close" animation plays no second "close" when it is destroyed
  (`src/wm/win.c`).
- **`dust`**, an animation output (0 to 1): the window breaks into some 25000
  specks that blow up and to the right, swept from its left edge
  (`src/backend/gl/gl_common.c`, `src/renderer/layout.c`). The client takes the
  window's contents with it before the frame goes, so the window is drawn from a
  copy: two are kept, at least 40 ms apart, so the one used was not made after
  the contents had gone. The window manager may say a frame is about to close
  (`_LUMEN_CLOSING`, which Lumen sets 50 ms before asking the client): from then
  on the copy is drawn, as a client empties its window as it goes and a frame
  still on its way to the screen would show it empty; if the window is still
  there 400 ms later it is drawn live again (`src/wm/win.c`, `src/event.c`). A
  window opening where dust still blows fades that dust out in 120 ms.
- **Frame pacing.** When a frame isn't finished by the next vblank it polls for it
  (every 0.5 ms, a few times) instead of skipping a whole refresh.
- **`smooth-move`**, **`smooth-move-time`** (ms, default 15): a window is drawn
  gliding after where the window manager puts it, so one dragged by the mouse
  moves evenly every frame.
- **`wobbly-windows`**, **`wobbly-style`** (`"curtain"` or `"sheet"`),
  **`wobbly-strength`** (0 to 3): dragged windows bend. "curtain" is a cloth
  simulation (Verlet particles held by distance constraints, after
  https://github.com/Ashutos1997/Cloth-Sim) hanging from the title bar, lit per
  vertex; once let go it glides back flat in a second. "sheet" is a net of
  springs held where the window was grabbed.

Building it as a subproject: `add_global_*` became `add_project_*`, its
`libconfig.wrap` (cloned and built with cmake when the system's libconfig is
older than 1.7) moved to Lumen's `subprojects/`, and three options were added: `exe_name`,
`install_extras` (picom-trans, picom-inspect, the .desktop files, the XDG
autostart entry and the pkg-config file, which would clash with a picom
package) and `ndebug`.
