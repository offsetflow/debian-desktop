# Debian 桌面维护

桌面配置和源码集中在 `~/workspace/personal/debian-desktop`。从 TTY 执行 `startx` 或 `dwm-right` 时外接主屏位于右侧，`dwm-left` 将它放在左侧。保存工作后再退出会话。按 `Alt + Shift + Q` 会结束 X11 及其中的应用。

## 目录和入口

| 路径 | 主要职责 | 修改后如何生效 |
| --- | --- | --- |
| `x11/xinitrc`、`x11/setup-monitors.sh` | 显示器、壁纸、输入法、Lumen、通知、锁屏和最终的 dwm 进程 | 下次启动 X11 |
| `x11/app-scale.py`、`scripts/install-app-scale.py` | 按启动屏幕选择缩放，维护用户命令和桌面入口 | 运行安装脚本，完全退出相应应用后再启动 |
| `suckless/dwm/` | 布局和按键在 `config.def.h`，窗口状态在 `motion.h`，总览在 `overview.h`，顶栏协议在 `panel.h` | 运行 `scripts/install-suckless.sh` 后重新登录 |
| `suckless/st/`、`suckless/dmenu/` | 终端和启动器，分别维护各自的 `config.def.h` | 同一安装脚本，新开窗口生效 |
| `picom/picom.conf`、`picom/vendor/lumen/` | 合成配置、Lumen 源码和着色器。版本记录在 `picom/SOURCE_VERSION` | 改源码才需运行 `scripts/install-picom.sh`，下次登录加载 |
| `polybar/` | 双屏启动、布局、日历、通知中心、设备控制和提示 | 下次启动顶栏 |
| `polybar/widgets/`、`polybar/fonts/` | 主屏拖动换位、工作区预览、音乐卡片、频谱和私有字体 | 改 `xpanel.c` 时运行 `scripts/install-polybar.sh`，下次启动顶栏加载 |
| `dunst/dunstrc` | 通知外观和历史。音量、亮度提示不进入历史 | 在桌面执行 `dunst/launch.sh` 重载 |
| `lockscreen/` | `lock.sh` 调用 i3lock-color，`background.py` 只生成模糊背景 | 下次锁屏 |
| `cava/` | 全屏冰蓝频谱、音源选择和退出时还原终端 | 下次运行 `cava-music` |

窗口管理器向 Lumen 发布 `_DWM_LUMEN_V1`。更新 `picom/vendor/lumen/include/picom/dwm-motion.h` 后一起重编 dwm 和 Lumen。顶栏读取 `_DWM_LUMEN_CLIENT_V1`，用 `_DWM_LUMEN_SWAP_V1` 请求 dwm 换位。更新 `panel.h` 后一起重编 dwm 和顶栏组件。只有主屏注册手势和托盘，副屏有自己的工作区。

当前默认采用左主右栈、55% 主区、5px 间距和 3px 蓝色焦点边框。Lumen 使用布帘拖动、10px 圆角和强度 6 的双重 Kawase 模糊。主屏的 20 根柱宽 3px、间距 2px，目标是每秒 40 帧。全屏 CAVA 使用独立配置。[快捷键速查](../KEYBINDINGS.md)

## 4K 外屏和 1080p 内屏

- 这台 R7000 与 VX2479-4K-HD 通过 HDMI 连接时，已确认稳定的模式为 **3840×2160、59.94Hz**。驱动首选的 60.00Hz 在这组设备上出现过黑屏。`x11/setup-monitors.sh` 仅在 HDMI 输出列出 4K 59.94Hz 时选择该时序。`x11/display-events.py` 随 X11 运行，在物理插拔时更新布局、顶栏、静态壁纸和锁屏缓存。拔掉外屏后内屏回到原点。
- `xrandr --current` 中星号标识实际刷新率。右侧 4K 和左侧 1080p 在顶部对齐，合计画布为 5760×2160。主屏保留原生像素，不做全屏插值。
- 内屏与 4K 屏的终端字号分别是 16px 和 32px，正常平铺蓝框分别为 3px 和 5px，间距为 5px 和 8px，顶栏总高为 40px 和 60px。st 读取 dwm 的工作区域，跨屏时保留用户的相对缩放。dmenu 跟随启动屏幕，宽度分别为 680px 和 1360px。锁屏使用仓库补丁 `lockscreen/per-monitor.patch` 分屏绘制日期、时间和指示环，安装脚本在临时目录内应用补丁，不修改认证逻辑。
- 在 **4K 屏启动用 200%，内屏启动用 100%**。把鼠标放在目标屏幕，用 `Alt + P` 输入 `spotify`、`google-chrome`、`idea` 或其他命令。多数 X11 应用只在首次启动时确定比例，拖动窗口或打开第二个窗口会沿用原有比例。要换屏幕比例，先从应用菜单完全退出，包括托盘后台进程，再从目标屏启动。
- `x11/app-scale.py` 按启动屏幕设置进程参数。Spotify、Chrome、MarkText 和 ChatGPT 使用设备缩放参数，IDEA 和 CLion 使用 `x11/jetbrains-4k.vmoptions`，Thunar、音量控制、LocalSend、FlClash、Zathura 和 Memory Analyzer 等使用 GTK 缩放，Flameshot 和输入法配置工具使用 Qt 缩放。保留显式缩放参数、用户 VM 选项及全局 Xft DPI。
- mpv、feh 和 nsxiv 只调整界面文字，保持视频、图片和壁纸的原始像素。nsxiv 启动时只更新默认的 `Nsxiv.bar.font` 资源。st 和 dmenu 的分屏逻辑在各自源码中，独立于 Python 启动入口。
- 安装或更新应用后运行 `./scripts/install-app-scale.py`。脚本在 `~/.local/bin/` 和 `~/.local/share/applications/` 中为已安装且受支持的程序生成入口，保留自定义命令和同名个人菜单。原有 JetBrains 和 Memory Analyzer 链接目标保存在 `~/.local/lib/debian-desktop/native/`。直接运行 `/usr/bin/spotify` 等厂商路径会跳过自动缩放。
- FlClash 的自启动开关由应用自己管理。通过 `startx`、`dwm-right` 或 `dwm-left` 登录时，`x11/start-flclash.py` 读取已启用的 `~/.config/autostart/FlClash.desktop`，等顶栏出现后使用分屏缩放入口启动。顶栏未就绪时最多等待约 3 秒，窗口管理器照常启动。已在运行的客户端不会重复打开。关闭该自启动项后下次登录不再拉起。订阅和节点配置保留在用户目录。
- Thunar 的 D-Bus 启动使用 `x11/thunar-scale.conf`，首次安装后可执行 `systemctl --user daemon-reload` 刷新用户服务定义，已运行的应用会继续运行。
- 如果在两次登录之间 GTK portal 因 X11 已退出而启动失败，登录脚本会在同步显示环境后异步重试。排查 FlClash 时用 `pgrep -x FlClash` 检查客户端，用 `ss -ltnp 'sport = :7890'` 核对本机监听进程是 FlClashCore。
- 安装检查可用 `./scripts/check.sh --desktop`。想确认应用按哪个比例启动，执行 `./x11/app-scale.py --scale`，输出 2 或 1。可用 `./tests/display_events_test.sh` 在模拟插拔中验证时序选择和内屏恢复，不操作日常显示器。

## 在已安装依赖的机器上更新

以日常用户在仓库根目录执行。只改某个组件时可以单独运行对应的安装脚本。

```sh
./scripts/install-suckless.sh
./scripts/install-picom.sh
./scripts/install-polybar.sh
./scripts/install-i3lock-color.sh
./scripts/deploy.sh --desktop
./scripts/check.sh --desktop
```

安装脚本把命令放在 `~/.local/bin`，把 `libdetails.so` 放在 `~/.local/lib/debian-desktop`。`picom` 指向 `lumen-dwm-compositor`。suckless 在临时目录生成 `config.h`。Meson 的构建目录默认为 `~/.cache/debian-desktop/lumen`。桌面部署管理 X11、dwm、Lumen、Polybar、Dunst、锁屏和 CAVA 的链接，并刷新应用缩放入口。完整的 `prepare.sh` 还会安装系统依赖并配置开发环境。

## 快速检查

- 在桌面执行 `./scripts/check.sh --desktop` 核对入口、依赖和顶栏动态库。用 `readlink /proc/$(pgrep -u "$USER" -x dwm | head -1)/exe` 核对实际运行的窗口管理器。当前窗口可通过 `xprop _DWM_LUMEN_V1 _DWM_LUMEN_CLIENT_V1` 点击检查。
- `Alt + Shift + L` 手动锁屏和 `xss-lock` 挂起保护共用 `~/.local/bin/lock-screen`。登录时异步预热背景。挂起时只读缓存，缓存不可用则采用深蓝底。密码验证由 i3lock-color 和系统 PAM 完成。
- `lock-screen --preview "$HOME/.cache/lock-preview.png"` 只输出拼接后的双屏背景。时钟、日期和输入反馈由锁屏程序实时绘制。
- 查看 `~/.cache/picom/picom.log`、`~/.cache/polybar/<显示器名>.log` 和 `~/.cache/polybar/details.log`。设置了 XDG 缓存目录时按该路径查找。
- 可在本机安装好新版后运行隔离测试。需要可用的 `xvfb-run`、`Xvfb`、`xauth`、`dbus-run-session`、Mesa 软件渲染和 XTest。测试在私有显示器、主目录与消息总线上启动实际程序，音频使用模拟输入。锁屏测试不会提交密码或触发真实挂起。

```sh
for mode in details dual grid stress glow opening meter panels cava lock lock-dual sleep fallback hidpi apps lock-hidpi
do
    ./tests/desktop/run.sh "$mode" || break
done
dbus-run-session -- /usr/bin/python3 -B tests/desktop/spectrum.py
```
