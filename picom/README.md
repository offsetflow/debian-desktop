# Lumen 合成器

日常调整集中在 `picom.conf`。登录由 `x11/xinitrc` 调用 `launch.sh`，只启动用户目录下的 `lumen-dwm-compositor`。常用命令 `picom` 指向同一文件。

- `SOURCE_VERSION` 记录来源与上游版本。Meson 直接使用 `vendor/lumen` 和 `vendor/test.h`，构建过程无需再下载源码。
- `vendor/lumen/include/picom/dwm-motion.h` 是双方共享的窗口协议。`src/wm/dwm.c` 负责动画状态，`src/renderer/` 负责渲染。
- `scripts/install-picom.sh` 负责构建与安装。改协议后同时执行 `scripts/install-suckless.sh`。完整步骤见[桌面维护说明](../docs/desktop.md)。
