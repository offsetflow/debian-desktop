# Debian 桌面维护

桌面配置和源码集中在 `~/workspace/personal/debian-desktop`。从 TTY 执行 `startx` 或 `dwm-right` 时外接主屏位于右侧，`dwm-left` 将它放在左侧。保存工作后再退出会话。按 `Alt + Shift + Q` 在当前屏幕打开确认菜单。直接回车、Esc 或 15 秒不操作都会取消。按 ↓ 选中「退出桌面」再回车才会关闭当前 X11 会话及应用。菜单无法启动时保留会话。

退出按键由 `suckless/dwm/dwm.c` 和 `x11/confirm-quit.sh` 共同处理。更新 dwm 后，下次正常登录 X11 时生效。先执行 `make build`，再用 `make test-desktop DESKTOP_TESTS=quit` 在隔离的双屏会话中验证，避免在工作桌面上测试退出。

本页的 `tests/desktop/run.sh` 场景都要求先在当前工作区运行 `make build`。从零准备开发环境见[根目录说明](../README.md)。

## 只读诊断

遇到启动慢、窗口跨屏后大小异常或顶栏缺失时，用桌面用户在实际部署的仓库运行诊断。无需编译或重新登录。

```sh
cd ~/workspace/personal/debian-desktop
make status
make status JSON=1
make doctor
make doctor JSON=1
```

`make status` 只读 Git、构建与验证记录、工具链、版本目录和当前用户的进程信息，不连接 X11。以下几项可以帮助判断改动是否生效。

- **仓库与下次登录**对照构建输入的源码摘要。仅改文档时，Git 提交可以不同而源码相同。构建时有未提交改动的版本也能识别。JSON 的 `version.matches_repo` 只在两边都有可比摘要时提供，摘要差异也可能来自测试文件。
- **升级检查**显示当前工作区是否具备可复用的本机验证记录。JSON 使用 `verification.reusable`。升级时仍会重新核对。
- **当前 dwm**列出显示号和实际运行的版本。升级或回滚只影响下次登录，已运行的桌面可以与它不同。
- **Lumen、顶栏和显示器监听**分别核对可执行文件或 Polybar 配置所属的版本。热重载后版本不同会显示 `WARN`，并保留实际版本和进程数。进程缺失、重复或无法校验会单独提示。JSON 的 `versions` 按版本列出进程号，`unverified_pids` 列出归属待核对的进程。

`make doctor` 在此基础上检查登录入口、安装依赖和显示状态。原安装模式显示 `checkout`，没有版本清单。已保存版本数包含已选版本，逐版校验可运行 `make versions`。

从 SSH 或 TTY 运行时，只有当前用户目录下存在唯一匹配的本地 dwm 才会检查图形会话。有多个会话时可用 `DISPLAY=:0 make doctor` 指定实际显示号。没有会话仍可检查安装、代理和壁纸。诊断不切换版本、不启动应用、不修改屏幕设置、不下载资源，也不输出窗口标题、网址或环境变量内容。

- **启动估算**从 `startx` 到本次登录的顶栏进程创建，无法测量屏幕首帧。进程链缺失或顶栏疑似重载时跳过。
- **顶栏**逐屏核对 Polybar，并检查主屏的 `details.py` 是否仍在运行、是否属于该顶栏及其配置版本。副屏无需重复启动组件。若出现警告，可查看 `~/.cache/polybar/details.log`。
- **显示和窗口**按从左到右的顺序列出屏幕。倍率是每块物理屏幕的策略值，应用可能自行指定倍率。Chrome 只检查可见且应当铺满的窗口，包括单窗平铺、`monocle` 布局和 F11 全屏。浮动和分屏跳过。HDMI 校色仅读取现有曲线。
- **本机代理**检查 IPv4 端口 `127.0.0.1:7890` 是否监听，不发送网络请求，无法判断外网连通性。扩展图库未安装时跳过，已安装的图片会按清单校验。

`OK` 表示检查通过，`WARN` 提示需要核对，`SKIP` 表示当前条件下不适用或无法判断。只有出现 `FAIL` 时诊断才返回非零状态。`JSON=1` 以检查名为键，各项包含 `label`、`status` 和 `detail`。缺少图形会话等前提时会省略依赖它的检查项。

## 目录和入口

下表说明原安装模式下的各组件。使用[版本管理](#版本管理)后，修改桌面程序或会话脚本需重新执行 `make upgrade`，并在下次登录时加载。

| 路径 | 主要职责 | 修改后如何生效 |
| --- | --- | --- |
| `x11/xinitrc`、`x11/setup-monitors.sh`、`x11/monitors.py` | 显示器、壁纸、输入法、Lumen、通知、锁屏和最终的 dwm 进程 | 下次启动 X11 |
| `x11/desktop-randr.c`、`x11/hdmi-levels.c` | 启动时读取屏幕信息、监听显示器事件、控制 HDMI 校色 | 运行 `./scripts/install-randr.sh`，重新登录加载常驻监听器 |
| `x11/scale_policy.py`、`x11/scale_registry.py`、`x11/app-scale.py`、`scripts/install-app-scale.py` | 选择窗口缩放方式，维护用户命令和桌面入口 | 运行安装脚本，完全退出相应应用后再启动 |
| `x11/portal-scale.c`、`x11/portal-scale.conf` | 为 GTK Portal 的文件选择、打开方式、打印设置等对话框选择屏幕比例 | 编译、部署后，关闭已有选择框再重载 GTK Portal |
| `suckless/dwm/` | 布局和按键在 `config.def.h`，窗口状态在 `motion.h`，总览逻辑和绘制在 `overview.h`、`overview_ui.h`，顶栏协议在 `panel.h` | 运行 `scripts/install-suckless.sh` 后重新登录 |
| `suckless/st/`、`suckless/dmenu/` | 终端和启动器，分别维护各自的 `config.def.h` | 同一安装脚本，新开窗口生效 |
| `picom/picom.conf`、`picom/chatgpt.glsl`、`picom/vendor/lumen/` | 合成配置、Lumen 源码和着色器。版本记录在 `picom/SOURCE_VERSION` | 改源码才需运行 `scripts/install-picom.sh`，下次登录加载 |
| `polybar/` | 双屏启动、布局、日历、通知中心、设备控制和提示 | 下次启动顶栏 |
| `polybar/widgets/`、`polybar/fonts/` | 主屏拖动换位、跨屏光圈、工作区预览、音乐卡片、频谱和私有字体 | 改 `xpanel.c` 或 `motion.c` 时运行 `scripts/install-polybar.sh`，下次启动顶栏加载 |
| `dunst/dunstrc` | 通知外观和历史。音量、亮度提示不进入历史 | 在桌面执行 `dunst/launch.sh` 重载 |
| `lockscreen/` | `lock.sh` 调用 i3lock-color，`background.py` 只生成模糊背景 | 下次锁屏 |
| `cava/` | 全屏冰蓝频谱、音源选择和退出时还原终端 | 下次运行 `cava-music` |

窗口管理器向 Lumen 发布 `_DWM_LUMEN_V1`。更新 `picom/vendor/lumen/include/picom/dwm-motion.h` 后一起重编 dwm 和 Lumen。顶栏读取 `_DWM_LUMEN_CLIENT_V1`，用 `_DWM_LUMEN_SWAP_V1` 请求 dwm 换位。更新 `panel.h` 后一起重编 dwm 和顶栏组件。只有主屏注册手势和托盘，副屏有自己的工作区。

当前默认采用左主右栈、55% 主区。Lumen 使用布帘拖动、分屏圆角和强度 6 的双重 Kawase 模糊。主屏 20 根频谱柱随顶栏字号缩放，目标是每秒 40 帧。全屏 CAVA 使用独立配置。[快捷键速查](../KEYBINDINGS.md)

ChatGPT 桌面版的普通窗口使用 [chatgpt.glsl](../picom/chatgpt.glsl) 给深色聊天区和侧栏加磨砂。窗口底色 `#161616` 至 `#181818` 透出 20% 的模糊背景，其他颜色的效果随色差增大而减弱。文字和图标保持原色，图片中相同的深灰色也可能透出背景。全屏、对话框和浏览器不使用这条规则。要调节透出比例，修改着色器里的 `0.20`，保留 `picom.conf` 中用于启用背景合成的 `opacity = 0.999`。

普通提示框的不透明度为 92%，应用专用规则仍可覆盖。GLX 开启 `dithered-present`，先在 16 位每通道的缓冲里合成模糊、阴影和半透明内容，再用居中的 16×16 Bayer 阈值量化到 8 位，减轻暗部色带。它会增加显存占用，不改变 HDMI 位深。若需要对比，可在 `picom/picom.conf` 中单独关闭此项，保留垂直同步和所有动效。

拖动变形和关闭消散时，Lumen 合并新旧画面的覆盖范围，给变形和粒子位移留出边界。缺少可用的历史画面时仍会整屏重绘。消散复用粒子参数和网格缓冲区，粒子数量、轨迹和时长保持不变。窗口总览和顶栏预览会批量发送 XCB 请求，再收取各窗口的结果。

拖动窗口时，Lumen 在每个裁剪矩形内让相邻网格共享顶点。每个交点只计算一次位移和明暗，仍按原来的 8×24 像素网格和三角形顺序绘制。运行 `sh tests/lumen_dust_test.sh` 可一起检查拖动网格、阴影裁剪与关闭粒子。

### 主屏灵动岛

主屏顶栏中央的灵动岛由 `polybar/widgets/details.py` 负责，复用已有的媒体播放器、CAVA 频谱和音量、亮度接口。左键点击时钟打开日历，右键切换播放器。播放时点击迷你岛可控制音乐。滚轮调节音量。副屏保持原生日期和独立的音量、亮度提示。

灵动岛使用一个不获取焦点的透明窗口，固定画布为 360×184 逻辑像素。时钟、迷你播放器、音量和亮度共用顶栏内的 360×36 区域，4K 屏上为 540×54 物理像素。展开前恢复完整合成范围，收起动画结束后再裁回顶栏。圆角点击区域跟随动画变化，透明区域不拦截点击。

动画跟随 GTK 帧时钟，过渡结束就移除帧回调。连续调节音量或亮度时，进度条从当前位置过渡到新值，外框按原节奏展开。重复收到同一数值只延长停留时间。时钟按分钟更新，频谱沿用已有的音频数据，仅刷新波形区域。全屏、隐藏顶栏、锁屏、工作区总览、启动器和控制中心会暂时隐藏灵动岛。合成器不可用时，底层的 Polybar 日期仍可使用。

蓝牙连接和断开由 BlueZ 通知。充电状态和低电量来自 BAT0 的内核事件。普通通知仅显示 Dunst 当前显示的条数，点击可查看通知中心。通知正文和操作仍由 Dunst 展示，勿扰时不提示。运行 `make test-desktop DESKTOP_TESTS=island` 可在隔离的 X11 会话中验证交互、动画和分屏期间的重绘。

### 窗口换位和工作区动效

dwm 立即提交布局，Lumen 在同一帧时钟上绘制过渡。快捷键和鼠标输入不等待动画结束。

- 平铺和网格布局在单窗铺满与分屏之间切换时，原窗口用 220 毫秒缓入缓出。阴影全程跟随窗口。矩形窗口只对阴影边缘做高斯模糊，保留圆角和焦点光晕。带异形遮罩的窗口仍按完整形状计算。
- 铺满工作区和左右分屏时，矩形窗口可复用尺寸、圆角和阴影参数一致的阴影图。普通和高分屏各保留一张全尺寸图和最多两张分屏图，画布尺寸变化时释放。3840×2100 工作区的全尺寸图约占 32 MiB，默认左右两列合计约 31 MiB，均不含窗口内容。消散时，原尺寸下同一行尚未移动的相邻粒子一起绘制，移动后仍逐个计算轨迹和透明度。
- 消散用的窗口快照和当前帧一起提交到 GPU，避免在交换缓冲后等待下一次刷新。桌面从空闲恢复时，Lumen 会在处理窗口更新前请求一次 Present 通知。持续动画仍跟随显示器的垂直同步。
- 从单窗切到分屏时，原窗口最多保留一张全尺寸快照的显存空间，3840×2100 时约占 31 MiB。恢复铺满时会用当前画面完整覆写。隐藏窗口、退出平铺和网格布局或工作区尺寸改变时释放。
- 在 NVIDIA 上，从静止状态关闭分屏窗口时，Lumen 最多等 2 毫秒接收 dwm 的铺满通知，收到后立即安排绘制。若上一帧仍在提交，会提前检查完成状态。正在播放的动画不等待布局通知，显示继续跟随垂直同步。
- 磨砂窗口直接覆盖静态壁纸时，Lumen 会保留一张按原精度模糊的工作区背景。关窗铺满时按每帧实际范围取用，3840×2100 的 16 位背景约占 62 MiB 显存。更换壁纸或改变画布尺寸会释放旧背景。下方有其他窗口或视频壁纸、需要圆角遮罩或模糊淡入淡出时，仍逐帧计算模糊。
- 如果重排、开窗或关窗动画刚开始的 50 毫秒内出现超过 50 毫秒、短于 500 毫秒的帧间隔，动画进度只推进 33 毫秒，避免一次跳过大部分过渡。此时动画实际用时会延长。长时间挂起后仍按实际时间结算。
- `Alt + Enter` 提升主窗口，或在平铺、网格中拖动换位。两个位置分离时，窗口在 240 毫秒内交错移动。焦点窗口略微上浮，另一个窗口缩小后归位。调整分隔线仍沿用普通布局过渡。
- `Alt + 数字` 和顶栏切换工作区时，进入与离开的窗口按标签方向移动各自宽度的 22% 和 15%，在 220 毫秒内缩放和渐隐渐显。两边共有的窗口只响应布局变化。反向切换从当前画面接续。
- Chrome 窗口完全移出屏幕且切出动画结束后，Lumen 才会向它标记 `_NET_WM_STATE_HIDDEN`，让浏览器自行暂停不可见页面的重绘。切回、打开总览或停止合成器时，Lumen 会撤回自己添加的标记。网页可根据可见性调整视频或后台任务。
- `Alt + A` 打开当前屏幕的工作区网格。方向键选区，Tab 选窗口，空格展开全部九区，逗号或句号切换预览屏幕。点击或回车时缩略图放大回到实际窗口位置。每个共享窗口只获取一次图像，在对应工作区各绘制一份。拖拽只移动当前标签，其他标签保留。中键向应用发送 `WM_DELETE_WINDOW`，不强制结束进程。
- 总览仅在展开时监听 XDamage。XRender 在 X 服务器内按比例缩放，连续更新合并到约 16 毫秒一次。XDamage 不可用时保留静态快照。拖动换区时复用尺寸未变的窗口图像和订阅，仅重画受影响的卡片和工作区。每分钟只刷新时钟数字区域。退出时释放图像和事件连接。
- Lumen 负责 230 毫秒进出场和 180 毫秒拖动归位。四角高亮跟随工作区选择，支持 X Shape 时只合成四个发光角，保留原来的光晕和移动曲线。
- `focus.py` 监听焦点变化，合并 20 毫秒内的事件。同屏四角沿窗口位置过渡 220 毫秒，停留 120 毫秒后用 260 毫秒淡出。每档缩放各复用四个小窗口，空闲时清空并移至屏外，停止动画回调，顶栏退出时释放。跨屏在目标屏重新定位。提示不截获输入，锁屏、总览、全屏和控制中心打开时抑制。

布局与总览的维护入口如下。

| 修改内容 | 代码入口 | 重点验证 |
|---|---|---|
| 平铺、网格、单窗口边框与后台工作区的卡片位置 | [layouts.h](../suckless/dwm/layouts.h) | `sh tests/dwm_gaps_source_test.sh` 直接编译布局函数，覆盖 0 到 64 个窗口、缩放与间距 |
| 选择、拖拽、共享窗口的标签和堆叠顺序 | [overview.h](../suckless/dwm/overview.h) | `motion`、`grid` 检查跨区换位、取消、关闭和窗口身份 |
| 缩略图采集、缓存复用、重绘和释放 | [overview_thumbnails.h](../suckless/dwm/overview_thumbnails.h) | `motion` 检查拖动时无关卡片保持静止、变化时仍可刷新，以及关闭后释放连接和浮窗 |
| 背景、时钟和选框 | [overview_ui.h](../suckless/dwm/overview_ui.h) | `panels`、`motion` 和 `make benchmark` |

窗口数量在单次布局内统计。真实平铺按应用实际接受的尺寸分配余下高度，后台工作区的缩略图则按所在标签重建分栏。总览先为新卡片接管仍有效的图像与订阅，再释放旧资源。修改后运行 `make build` 和 `make test-desktop DESKTOP_TESTS="motion grid panels transfer stress"`。

## 4K 外屏和 1080p 内屏

- R7000 通过胜为 DHK1202G 接优派 VX2479-4K-HD 时，RGB 60 Hz 曾持续黑屏。启用下方专用配置后，外屏以 **3840×2160、60.000 Hz、YCbCr 4:2:0 有限范围** 工作。内屏保持 1920×1080。4:2:0 会降低彩色细线和文字边缘的色彩分辨率。
- 登录和热插拔共用 `x11/monitors.py`。HDMI-0 直连优派 HDMI 2 使用实测的 533.280 MHz / 4000 / 2222 时序。经 KVM 且加载专用 EDID 时只用 594 MHz / 4400 / 2250 时序。两者都是 4K 60.000 Hz，必须分别核对 EDID、像素时钟和同步参数。匹配不到时仍选 4K 59.94 Hz。每次读取当次 RandR 模式 ID 并核对输出和坐标。不要写死 ID 或在 HDMI-0 上用 `--auto`。连续三次无法取得安全布局时保留内屏。
- `x11/display-events.py` 在登录时记录当前布局，随后由 `desktop-randr --watch` 接管同一个进程和会话锁。它直接订阅 XCB RandR 输出事件，空闲时阻塞等待。最后一次通知后等待 450 毫秒，再启动一次 Python 处理器，按实际变化更新布局、顶栏、静态壁纸和锁屏缓存。拔掉外屏后内屏回到原点。模式列表晚到时可由同一接口的后续 RandR 事件恢复，异常见 `~/.cache/debian-desktop/displays.log`。
- `xrandr --current` 中星号标识实际刷新率。右侧 4K 和左侧 1080p 在顶部对齐，合计画布为 5760×2160。主屏保留原生像素，不做全屏插值。
- 顶栏亮度图标支持滚轮调节，每次 5 个百分点，范围 40% 到 100%。左键只刷新读数。调节只作用于当前输出的颜色查找表，显示模式和硬件背光保持原样。
- **优派 HDMI 直连**在 533.280 MHz、4K 60 Hz、RGB 全范围下，按原始线性曲线等比例缩放红、绿、蓝三个通道。每个档位都从基准重新计算，100% 恢复最初的 1.00。支持 NVIDIA 默认和标准线性两种 1024 点曲线，重载顶栏时保留已识别的当前档位。
- **经 KVM 输出**时，仅在受支持的 594 MHz 或 4K 59.94 Hz 模式且实际信号为 YCbCr 4:2:0 有限范围时应用高亮校正。此时顶栏 100% 对应 `xrandr` 约 0.93，保留中性灰。恢复直连时才清除本程序识别到的旧 KVM 校色。
- 登录或显示器重连后，`polybar/launch.sh` 运行 `hdmi-levels apply`。控制器校验优派型号、EDID、独占输出、时序和颜色曲线，通过 NV-CONTROL 按 RandR 输出 ID 检查实际信号。识别失败、热插拔导致资源变化或遇到其他自定义曲线时拒绝写入。直接用 `xrandr --brightness` 会覆盖校色。可在桌面终端执行 `/usr/bin/python3 -B x11/hdmi_levels.py reset` 还原，执行 `/usr/bin/python3 -B x11/hdmi_levels.py apply` 按输出条件重新检查。
- 内屏与 4K 屏的终端字号分别是 16px 和 32px，正常平铺时的焦点边框宽度分别为 3px 和 5px，间距为 5px 和 8px，顶栏总高为 40px 和 60px。st 读取 dwm 的工作区域，跨屏时保留用户的相对缩放。高 DPI 时普通、粗斜体和中文回退字体统一用灰度抗锯齿，移回普通 DPI 时恢复系统字体配置。dmenu 跟随启动屏幕，宽度分别为 680px 和 1360px。锁屏使用仓库补丁 `lockscreen/per-monitor.patch` 分屏绘制日期、时间和指示环，安装脚本在临时目录内应用补丁，不修改认证逻辑。

鼠标从任一屏移入另一屏并停留约 65 毫秒后，指针周围显示 750 毫秒的蓝色双环。动画跟随鼠标，按目标屏倍率绘制，限制在目标屏内，点击可穿透。同屏移动、快速掠过接缝、单屏和锁屏时不触发。主屏顶栏通过 XInput2 接收移动通知，合并频繁事件，空闲时不轮询鼠标。

### R7000 直连优派，键鼠随胜为 KVM 切换

1. 台式机同时接胜为原装线的 USB 和 HDMI 两个插头，线的另一端接 KVM 输入。用普通 HDMI 线把 KVM OUT 接到优派 HDMI 1。
2. 笔记本只接另一路 KVM 原装线的 USB。用普通 HDMI 线把笔记本显卡直连优派 HDMI 2，保留 RGB 全范围和默认色阶。开启显示器的「自动检测」，两台电脑都要能输出画面。
3. 已按下节保留 R7000 专用配置的用户，在新版 `make upgrade` 通过后运行 `./x11/kvm_xserver.py --direct`，下次使用普通 `startx`。它在原配置目录写入 `direct-hdmi` 标记，使 Xorg 读取真实 EDID。原来的 `display.bin` 和 `xorg.conf` 不变。实测直连为 **3840×2160、60.000 Hz、RGB 全范围、亮度 1.00**，无需旧的 0.93 补偿。

登录后 `x11/kvm_follow.py` 监听 USB 设备接入和断开事件。它识别本机共用的 Prolific 集线器、2.4G 键盘和雷蛇鼠标，检查内置键盘及显示器型号。切到台式机时，笔记本通过 DPMS 短暂熄屏，优派自动寻找 HDMI 1。切回笔记本时 KVM 停止输出台式机画面，笔记本立即亮屏，优派回到 HDMI 2。笔记本内屏也会熄灭，联动触发的熄屏最长约 15 秒，原有锁屏和休眠策略继续生效。

使用直连配置进入图形桌面或从 Windows 切回时，鼠标和操作焦点优先落在 HDMI-0。鼠标原先在内屏时会移到外屏中心，已在外屏则保留位置。两屏各自的工作区和现有窗口不动。普通新窗口跟随当前操作屏，应用自己的窗口定位规则仍然有效。切换时已锁屏会等解锁后再交接。单屏、拖动中或布局重叠时跳过。手动移回内屏可正常使用，不会持续拉回。开机自检和文字登录不受影响。

KVM 切回并完成外屏交接后也会出现同款双环。登录和跳过交接时不显示光圈。KVM 提示由短时进程绘制，不阻塞键鼠切换，顶栏收到提示后更新鼠标所在屏幕，避免下次移动时重复提示。

更换键鼠接收器或集线器时先核对 USB 型号。启动时键鼠在 Windows 上、单独拔出接收器或内置键盘掉线时，不触发新的熄屏。可查 `$XDG_RUNTIME_DIR/dwm-kvm.log`。临时跳过外屏定位与监听用 `KVM_FOLLOW=0 startx`。要恢复两台视频都经过 KVM 的旧接线，运行 `./x11/kvm_xserver.py --via-kvm`，退出图形会话、恢复旧接线，再运行 `startx`。

### R7000 视频也经过 KVM 的启动方式

已启用时，在文字终端照常执行 `startx`。**换屏、换接线或外屏异常时，先退出图形会话，再用 `startx -- -nolisten tcp`**。这个命令只在本次启动跳过用户的 `.xserverrc`，由系统读取真实 EDID。指定 `CustomEDID` 后 Xorg 无法据此判断实际接了哪台屏幕。

重新安装时先执行 `make upgrade`，再在原接线的 59.94 Hz 桌面终端运行 `./x11/kvm_xserver.py --install`。也可在文字终端给 `--install` 传入本机已验证的 `display.bin` 路径。脚本检查机型、驱动、版本和 EDID，在 `~/.local/share/debian-desktop/kvm/` 中保存私有副本，将 `~/.xserverrc` 链接到仓库入口。已有的其他入口会保留。只对本用户下次登录生效，不写硬件或系统配置。回滚到不含该入口的版本、配置缺失或校验不通过时使用原始启动参数。

进入桌面后可用 `make doctor` 检查布局、顶栏和校色，用 `nvidia-settings -t -q '[dpy:HDMI-0]/RefreshRate3'` 查看三位小数的刷新率。驱动读数还需与屏幕实际画面核对。

### 缩放规则与自动登记

正常使用仍通过 `Alt + P`、终端里的命令名或应用菜单启动。查看一个应用的来源、处理方式和鼠标所在屏幕，可在图形桌面终端执行以下命令。查询不会启动应用，也不会打印浏览器网址、启动参数或个人环境变量。

```sh
cd ~/workspace/personal/debian-desktop
./x11/app-scale.py --scale
./x11/app-scale.py --explain zathura
./x11/app-scale.py --explain google-chrome
```

`managed` 表示该名称是否通过仓库启动器运行。`source` 为 `registered` 时使用仓库规则，`detected` 表示从系统软件识别，`unmanaged` 表示没有匹配的规则。`scale` 是鼠标所在完整屏幕的建议倍率。实际程序可以自行指定比例，也可能因模块不兼容而采用启动时的倍率。

| 位置 | 职责 |
| --- | --- |
| `x11/scale_policy.py` | 按需通过 `desktop-randr --scale` 查询指针所在屏幕。Qt 和诊断命令用 `--outputs` 读取所有屏幕。原生查询不可用时回退到 GDK。用物理像素判断长边至少 3840 且短边至少 2160 的完整输出，横竖屏均按 2 倍。其余按 1 倍。Qt 按输出名关联比例。顶栏和锁屏装饰保留高分屏 1.5 倍的设计。使用动态监视器模块的 Chromium 入口跳过启动倍率查询。 |
| `picom/vendor/lumen/include/picom/dwm-motion.h` | 原生窗口收到的是扣除顶栏后的工作区。沿用 dwm 的尺寸容差，处理 3840×2100 等工作区。不得把整个 X11 桌面画布当成单块显示器。 |
| `x11/scale_registry.py` | 固定规则、特殊程序及自动识别。显式规则优先。例如 Flameshot 按物理像素截图，pavucontrol 使用单独的 GTK4 模块。 |
| `x11/app-scale.py` | 按适配器处理本次进程的参数和环境。清理来自父程序的自动值，保留用户显式指定的比例。 |
| `scripts/install-app-scale.py` | 部署用户命令和菜单。轻量刷新模式只登记应用，不重编 JBR，不改 FlClash 自启动，不替换已有个人命令或菜单。 |

**新安装的软件**　每次登录 dwm 时异步刷新一次。用户级 `debian-desktop-scale.path` 监听 `/usr/share/applications` 和菜单缓存的变化，有事件才运行一次 `debian-desktop-scale.service`。没有轮询进程。自动登记结果在 `~/.local/lib/debian-desktop/auto-scale.json`，由启动器读取，不要手工编辑。刷新时通过 `readelf` 检查直接依赖，不启动待识别的程序。

- 处理可见的系统桌面入口。命令必须能对应到 `/usr/bin` 中同名的程序。直接链接 GTK3 的程序使用窗口缩放，GTK4 默认使用启动倍率，Qt 5/6 使用按屏幕名生成的比例。带明确 Electron 打包特征的程序仅使用公开的启动比例参数。仅经过验证的 Chromium 系应用才使用内部 GTK 布局适配。
- 跳过终端程序、隐藏入口、D-Bus 激活入口、脚本包装器、混用多个框架或无法可靠识别的程序。Flatpak、AppImage、仅安装在个人目录的程序和直接使用绝对路径的启动方式不保证自动接入。
- 需要特殊处理时，在 `scale_registry.py` 的 `SYSTEM` 中按命令名指定已有适配器，例如 `'example-viewer': 'gtk'` 强制仅使用启动倍率，`'example-viewer': 'native'` 保留应用自己的比例。修改后运行 `./scripts/install-app-scale.py --refresh`。已有窗口和驻留托盘的进程需要正常退出再打开。
- 如果监听未运行，执行 `systemctl --user status debian-desktop-scale.path`。重新部署服务定义后可执行 `systemctl --user daemon-reload` 和 `systemctl --user start debian-desktop-scale.path debian-desktop-scale.service`。仅本次会话需停止自动刷新时执行 `systemctl --user stop debian-desktop-scale.path`。已经安装的入口继续可用。
- 修改物理尺寸阈值后，按下文构建步骤更新 Chromium、Fcitx5 和锁屏。构建时从同一份策略生成临时 C/C++ 头文件。JetBrains 由启动器把阈值传给 agent。显示时序选择与 HDMI 色阶校正独立维护。

### 跨屏缩放

用 `Alt + Shift + ,` 或 `Alt + Shift + .` 移动窗口时，dwm 按来源屏的工作区判断窗口是否铺满。内容正好铺满的浮窗会适配目标工作区，普通小窗保留物理尺寸和相对位置。两屏的布局独立，应用请求改变尺寸时以窗口所在屏为准。鼠标拖动、F11 全屏和专用居中浮窗继续使用各自的规则。

按 `Alt + Shift + ,` 或 `Alt + Shift + .` 移动当前窗口。支持的程序在 4K 屏按 **200%** 绘制，在内屏按 **100%** 绘制。移动后焦点可能留在原屏，先把鼠标移到目标窗口再按反向快捷键。两屏保持原生分辨率和刷新率，全局 Xft DPI 不变。

首次安装或更新模块后，需要完全退出对应应用一次，包括托盘进程，再从 `Alt + P` 或用户菜单启动。之后跨屏无需重启。已经以 `--force-device-scale-factor=2` 运行的进程不会被强行关闭。手动指定的比例优先。

| 应用 | 工作方式与限制 |
| --- | --- |
| ChatGPT、Google Chrome、MarkText、Spotify | `x11/chromium-scale.c` 在目标进程内提供每块屏幕的 GTK3 逻辑坐标和比例。Chromium 自行重绘工具栏和内容。模块使用 GTK 3.24.49 的内部布局，启动前检查版本、类型大小。未安装或版本不匹配时按启动屏幕缩放。 |
| Thunar、Zathura、FlClash、LocalSend、Memory Analyzer | `x11/gtk-window-scale.c` 监听 dwm 的 `_DWM_LUMEN_V1` 工作区变化。Thunar 的文件窗口分别使用独立的 GDK 连接，可同时显示在不同屏幕上。其他 GTK3 窗口共用所属连接的比例，附属对话框跟随主窗口。 |
| 音量控制 pavucontrol | `x11/pavucontrol-scale.c` 只为这个 GTK4 程序启用 GIO 模块，按主窗口所在屏幕调整尺寸。 |
| Fcitx5 配置及其他 Qt 入口 | 用启动时连接的输出名设置 `QT_SCREEN_SCALE_FACTORS`。只接内屏启动、之后再插外屏的情况可能需重启应用。 |
| Flameshot 截图 | `Alt + Shift + A` 和托盘共用 X11 原生像素坐标。Flameshot 12 的选区横跨整张桌面，单独禁用自动缩放，避免 4K 画面偏到内屏或出现白块。手动设置的 Qt 比例仍然优先。 |
| IDEA、CLion | `x11/DwmScale.java` 使用 IDE 自带的 javac 构建用户级 Java agent，只在内存中调整 JBR 的 X11 屏幕比例查询。当前支持 JBR 25.0.3+9-329.124 和 25.0.4+1-508.27。其他版本和自选运行时沿用启动屏幕配置。保留用户 VM 参数，不改 IDE 文件和项目 JDK。隐藏顶栏后如果两屏逻辑尺寸完全一致，个别对话框可能要调整窗口大小才重绘。 |
| mpv、feh、nsxiv、zutty | mpv 使用自身的窗口比例调整屏幕文字，保留显式设置。后三者仍在启动时选字号。 |

更新缩放模块时执行 `./scripts/install-app-scale-modules.sh` 和 `./scripts/install-app-scale.py`。前者使用 `prepare.sh` 已列出的 GTK3、GLib 和 X11 开发依赖。后者在存在支持的 IDE 时生成 `~/.local/lib/debian-desktop/dwm-jbr25.jar`。用 `./tests/desktop/run.sh apps` 可在隔离的双屏 dwm 会话检查启动参数、GTK 比例和跨屏快捷键。

### 应用入口

- `Alt + Shift + P` 优先聚焦现有 FlClash 主窗口，必要时切换屏幕和工作区。没有受管主窗口时，调用与应用菜单相同的 `FlClash` 入口，无需配置独立的 Mihomo 控制端口。

- 标准网页和 HTML 文件默认使用 Google Chrome，`codex://` 保留给 ChatGPT。应用入口生成器对只含常规字符的可执行路径省去双引号，避免本机 xdg-utils 1.2.1 把引号当作文件名的一部分。保留需要引号的路径和原有启动参数。运行 `xdg-settings check default-web-browser google-chrome.desktop` 应返回 `yes`。用 `python3 -B tests/browser_entries_test.py` 在临时目录验证网页与自定义协议。
- 系统桌面入口变化时自动刷新。要重新生成受管理的菜单、编译 JetBrains 适配器或登记手动安装的 IDE，运行 `./scripts/install-app-scale.py`。脚本在 `~/.local/bin/` 和 `~/.local/share/applications/` 中为已安装且受支持的程序生成入口，保留自定义命令和同名个人菜单。原有 JetBrains 和 Memory Analyzer 链接目标保存在 `~/.local/lib/debian-desktop/native/`。直接运行 `/usr/bin/spotify` 等厂商路径会跳过自动缩放。
- FlClash 的自启动开关由应用自己管理。通过 `startx`、`dwm-right` 或 `dwm-left` 登录时，`x11/start-flclash.py` 读取已启用的 `~/.config/autostart/FlClash.desktop`，等顶栏出现后使用分屏缩放入口启动。顶栏未就绪时最多等待约 3 秒，窗口管理器照常启动。已在运行的客户端不会重复打开。关闭该自启动项后下次登录不再拉起。订阅和节点配置保留在用户目录。
- FlClash 在 4K 屏打开时，dwm 将主窗口居中放在顶栏下的工作区，内容区为 2048×1360 物理像素。缩小每帧绘制的范围可以改善「+」菜单动画。按 `Alt + Shift + F` 可切回平铺，再按一次恢复居中浮窗。手动调整后，切换工作区保留当前尺寸和位置。移到内屏或拔掉外屏时跟随内屏布局，移回 4K 屏重新居中。窗口内容随目标屏幕调整比例。
- 这条规则位于 `suckless/dwm/config.def.h` 的 `hidpifloats`，按 `WM_CLASS` 的类名和实例名精确匹配，排除对话框、附属窗口和固定尺寸窗口。可用 `./tests/desktop/run.sh apps` 验证。重新编译安装 dwm 后，下次正常登录加载新规则。
- Thunar 的 D-Bus 启动使用 `x11/thunar-scale.conf`，首次安装后可执行 `systemctl --user daemon-reload` 刷新用户服务定义，已运行的应用会继续运行。
- 如果在两次登录之间 GTK portal 因 X11 已退出而启动失败，登录脚本会在同步显示环境后异步重试。排查 FlClash 时用 `pgrep -x FlClash` 检查客户端，用 `ss -ltnp 'sport = :7890'` 核对本机监听进程是 FlClashCore。
- 安装检查可用 `./scripts/check.sh --desktop`。想确认鼠标所在屏幕的目标比例，执行 `./x11/app-scale.py --scale`，输出 2 或 1。可用 `./tests/display_events_test.sh` 在模拟插拔中验证时序选择和内屏恢复，不操作日常显示器。

## 文件选择器与共享对话框

浏览器或 FlClash 可以把打开、保存文件等请求交给独立的 `xdg-desktop-portal-gtk` 服务。它不继承调用方的启动参数。用户级 systemd 配置仅为此服务加载 GTK3 模块，保留原生选择器、文件过滤、权限和 URI 返回流程。模块只在 dwm 的 X11 会话中工作，尊重显式的 `GDK_SCALE`。

在弹窗创建时读取 dwm 当前焦点窗口的工作区域，没有可用窗口时使用鼠标所在屏幕。4K 弹窗通过单独的 GTK 显示连接按 2 倍绘制，内屏仍用 1 倍，两边可同时打开。比例在打开时确定，跨屏拖动已打开的对话框不会重新缩放。应用自己绘制的窗口由应用侧控制，顶栏和全局 Xft DPI 不受影响。

使用 `libgtk-3-dev` 和现有 X11 开发头文件编译。按下面的步骤安装、部署后执行 `systemctl --user daemon-reload`。重启后端会取消未完成的请求，确认文件框和打印框均已关闭后，可用 `systemctl --user restart xdg-desktop-portal-gtk.service` 让模块即时生效。不需要退出 dwm。用 `./tests/desktop/run.sh portal` 在隔离双屏上验证。

## Fcitx5 分屏候选框

在 X11 会话中，拼音候选框根据输入光标所在的显示器决定字号。横向 3840×2160、纵向 2160×3840 及以上的屏幕使用至少 192 DPI，内屏沿用原有 DPI。候选框已打开时，输入光标跨屏会重新排版。同屏移动沿用原有的定位逻辑。字体、输入法配置、词库、托盘、菜单和全局 `Xft.dpi` 保持原值。

Debian 13 的 Fcitx5 5.1.12 在主屏上以全局 DPI 为基准。仓库里的 `fcitx5/candidates-4k.patch` 只改 Classic UI 的 X11 输入面板。`scripts/install-fcitx5-scale.sh` 校验 Debian 源码包摘要，使用系统开发头文件构建用户组件。已有源码包时可设置 `FCITX5_TARBALL` 指向本地 `fcitx5_5.1.12.orig.tar.xz`。开发依赖列在 `scripts/prepare-desktop.sh` 的 `fcitx_headers` 中。

`x11/xinitrc` 通过 `fcitx5/launch.sh` 仅为输入法设置组件目录。安装位置是 `~/.local/lib/debian-desktop/fcitx5/<fcitx5-modules 的包版本>/libclassicui.so`。系统包版本变化后，旧组件不会自动加载。匹配新版本后重新编译即可。已有自定义 `FCITX_ADDON_DIRS` 的会话沿用用户设置。

正常登录会自动加载。若需立即生效，先完成当前输入，在已有 X11 会话内运行 `./fcitx5/launch.sh`。这会替换输入法进程并取消未完成的拼音。用 `grep libclassicui.so /proc/$(pgrep -u "$USER" -x fcitx5 | head -1)/maps` 核对使用的路径。临时恢复系统组件可在完成输入后运行 `env -u FCITX_ADDON_DIRS fcitx5 -rd`。

## 顶栏和弹层

- 控制中心弹出时，Lumen 在 260 毫秒内把整块面板从 96% 放大至原尺寸，轻微上浮，背景模糊随之淡入。关闭时立即释放键鼠，合成器用 180 毫秒将最后一帧缩小、下移并淡出。连续开关能从当前进度反向播放。面板内部的切页和时钟放大仍由 GTK 绘制。
- 控制中心只缓存最近一个倍率下的半透明渐变和边框，4K 下约占 5 MiB。桌面背景仍由合成器实时模糊。音量、亮度和悬停反馈按区域重绘，切页、换屏和提示条显隐时完整重绘。双屏测试 `hub` 比对局部刷新和完整绘制的像素，并检查快速反向调节时的进度衔接。
- `Super + Space` 打开控制中心，其他入口见[快捷键速查](../KEYBINDINGS.md#控制中心)。主屏顶栏通过现有 XCB 连接注册快捷键。`polybar/widgets/hub.py` 负责页面、窗口和设备操作，`hub_view.py` 共享绘制和点击区域。面板随指针所在屏幕缩放，切屏按钮只移动面板和亮度目标，不切换视频源。锁屏时释放输入并隐藏预览。关闭后移除时钟和动画回调。
- `hub_input.py` 处理快捷键长按、输入法和滚动。搜索时优先让输入法处理回车与 Esc，离开搜索页后忽略迟到的输入。触控板滚动只在同一控件上累积，壁纸栏中的多张卡片视为同一控件。
- `hub_motion.py` 按同一时间点计算切页、刻度时钟缩放和滑条过渡。切页持续 260 毫秒，滑条持续 150 毫秒。中途反向时从已显示的位置接续，切到壁纸栏时重置起始坐标。用 `tests/hub_motion_test.py` 直接给定采样时刻，无需等待实际帧到达。
- 主页和放大视图共用三针时钟，短粗针指小时，长针指分钟，强调色细针指秒。表盘下方保留 24 小时制时间、星期和日期。指针和文字使用同一次本地时间读数。时钟可见时每秒更新指针，跨分钟时更新缓存的表盘和文字，切到其他页面或收起控制中心时停止计时。
- 控制中心在 4K 和 1080p 屏分别以 2.25 倍和 1.25 倍绘制。毛玻璃面板宽约 1098 和 610 像素，壁纸预览只在底部显示操作区。切页时复用表盘和图标图层，只在外框、提示区或屏幕比例变化时更新 X11 形状。关闭时释放图层。通知仅在主页或通知页显示期间每两秒读取一次，选中项跟随通知 ID。
- `hub_controls.py` 沿用 `brightness.sh` 和 HDMI 校色保护，拖动时合并目标。音量跟随顶栏的 Pulse 订阅，滚轮按当前设备的实际音量相对调整。`hub_lists.py` 使用 Gio 应用条目和已安装的预设程序，搜索文本不交给 Shell，应用输出和顶栏分开。无线网络和蓝牙列表来自 NetworkManager 和 BlueZ，更多操作用 `nmtui`、`bluetoothctl`。
- 点击咖啡杯开启“保持唤醒”，暂停空闲熄屏、自动锁屏和自动挂起。收起控制中心后仍然生效。同一次登录中，热重载或插拔显示器导致顶栏重启时，新顶栏会从 dwm 的 `_NET_SUPPORTING_WM_CHECK` 窗口读取 `_DWM_LUMEN_KEEP_AWAKE`，自动恢复唤醒。再次点击咖啡杯或注销后恢复原来的空闲策略。手动锁屏、手动挂起和合盖行为不变。
- `hub_controls.py` 通过独立的 X11 连接调用 `XScreenSaverSuspend` 暂停屏保和 DPMS 计时，同时用 `systemd-inhibit --what=idle` 阻止 logind 执行空闲动作。顶栏退出时会释放两项保护。开启期间 `xset q` 显示的超时值不变，可用 `systemd-inhibit --list` 查看 Lumen 的 `idle` 项。
- `Super + Y` 进入斜切壁纸选择器。`hub_walls.py` 按需读取用户图库，最多缓存九张缩略图。`hub_wall_view.py` 用同一套斜切几何绘制和检测点击。滚动时从当前位置接续，选图后用 650 毫秒视差横滑，松开操作且动画结束后停止请求帧。选择器按可见玻璃面板的底边定位，居中留出屏高约 3.5% 的间距。快捷键跟随指针所在屏，复用隐藏窗口时在显示前重新设置位置和大小。预览按整屏裁图，留出 dwm 当前顶栏区域。移除下方按键提示，错误在标题行显示。取消不写入状态。确认后调用 `wallpapers/set-wallpaper.sh`，两屏一起使用选定的静态壁纸，原动态壁纸会停止。
- 在任一屏的顶栏滚动音量或亮度时，底部居中的胶囊显示该次操作的实际读数。进度条用 180 毫秒过渡，连续操作从当前进度接续，最后一次操作 1 秒后用 180 毫秒淡出。右键静音显示静音图标。初始读取、左键刷新和后台音量变化不弹窗。锁屏、总览和启动器打开时隐藏胶囊。主屏组件或合成器不可用时保留 Dunst 提示。
- `accent.py` 仅从静态壁纸的主屏区域取 48×27 色样，通过 `_DWM_LUMEN_ACCENT` 共享强调色。顶栏、刻度时钟、控制中心、音量和亮度浮层、工作区总览、跨屏光圈、焦点角标以及聚焦窗口的边框和外发光共用该色。dwm 和 Lumen 在启动和属性变化时读取颜色，已打开的窗口同步更新，未聚焦窗口保留灰边。未取到合适颜色时使用原来的蓝色。视频播放时沿用静态底图，预览和取消不影响当前主题。
- 工作区选中背景由主屏组件跟随当前 Polybar 绘制，使用和窗口切换相同的 220 毫秒三次缓出。每帧只刷新上一帧与当前帧覆盖的范围，反向切换从当前位置继续。跨屏焦点变化时直接切换到对应顶栏。标签和下划线仍由 Polybar 绘制，点击和悬停区域不跟着动画移动。
- 工作区切换后，如果顶栏还显示旧下划线或暂时没有下划线，组件在 85 毫秒的确认期内每隔约 17 毫秒复查。到期后仍未更新时再延迟核对一次，空闲时不轮询。前后标签的位置和宽度相同时，背景保持原位。dwm 仅在工作区名称列表变化或被外部改写后重新发布名称。同类窗口之间切换焦点仍会正常更新活动窗口。
- 修改以上效果后，运行 `make build` 和 `make test-desktop DESKTOP_TESTS="hub hub_motion panels brightness hidpi dual"`。测试在隔离 X11 会话验证动画中间帧、关闭时释放键鼠、连续切换、点击、预览、两屏位置和通知历史，不调节实机亮度或音量。

- `Alt + F` 开启整屏浮动布局后，对应顶栏显示琥珀色叠窗图标。按 `Alt + T` 回到平铺。单个浮窗不触发图标。dwm 在布局或显示器变化时更新根窗口属性 `_DWM_LUMEN_FLOAT_BARS`，主屏组件通过现有 XCB 事件循环通知对应的 Polybar。升级时同时安装 dwm 和 `libdetails.so`，用 `./tests/desktop/run.sh transfer` 验证。
- dwm 会话的输入法状态由 Polybar 显示，左键点击「中 / EN」切换输入法，右键打开 Fcitx5 设置。没有输入上下文时显示键盘图标。用户版 Classic UI 通过 `fcitx5/polybar-tray.patch` 仅在启动脚本指定时停用自己的 XEmbed 托盘图标。Flameshot 和其他应用仍由原生托盘显示。回退到系统版输入法时，原生输入法图标可能重新出现。
- 主屏组件通过 `libpulse-mainloop-glib0` 订阅音量和默认输出设备变化，合并短时间内的重复事件，再向两屏推送音量。声音服务断开时每 5 秒重试连接。滚轮每次改变 5%，右键静音，左键打开音量控制。
- 顶栏的日历和通知中心在各自的弹窗进程中加载 GTK，每次打开只启动一次 Python。缺少绑定时，日历会尝试启动 `gsimplecal`，通知中心会在运行目录的日志中提示所需依赖。
- 通知弹窗和控制中心通过 `widgets/notification_history.py` 读取 Dunst 历史。每个视图只保留一个异步请求，关闭时停止定时器并取消待处理请求。D-Bus 接口不支持操作时可回退到 `dunstctl`，写操作超时后不会重放。只有独立通知弹窗会在打开时归档已显示通知。悬停时只刷新受影响的卡片和清除按钮。
- `Alt + P` 启动器先用 1×1 图面初始化绘图环境，确定屏幕和菜单尺寸后再分配实际图面。上下移动选择项时，同一页只重绘旧行和新行。翻页、搜索和横排模式仍按完整菜单绘制。
- 主屏组件通过 Fcitx5 的 D-Bus 接口每秒异步查询一次状态，只在变化时刷新同一 X 会话的两条顶栏。
- 每屏亮度采用 Polybar IPC。启动和显示器重连时各读取一次，滚轮只更新当前屏，左键重新读取。其他软件直接写入 Gamma 后可用左键刷新。空闲时不轮询。
- 聚焦的工作区显示应用图标和短名，如 FlClash、CLion、IDEA、Code、Term。其他已占用的工作区只显示图标。每屏保留当前空工作区的编号，其余空工作区不占点击区域。主屏悬停 230 毫秒可预览，点击预览或图标可切换工作区。
- dwm 按窗口的 `WM_CLASS` 查找 `suckless/dwm/config.def.h` 中的 `app_labels`，首次读取后按窗口缓存。应用修改或删除 `WM_CLASS` 时重新获取标签。更换网页或文件标题不会触发标签查询。添加映射时，`polybar/config.ini` 的 `icon-N` 左侧要与标签完全一致，包括空格。右侧用第 5 个字体 Symbols Nerd Font Mono 统一图标宽度。运行 `tests/dwm_dynamic_desktop_names_source_test.sh` 和 `tests/desktop/run.sh apps` 验证。
- 日历、通知中心、音乐和预览卡片在内屏和主屏分别留出 7px、10px。通知中心的正文最多显示两行。Dunst 跟随键盘焦点，按每块屏幕的实际 DPI 缩放字号、图标、卡片和顶栏偏移。当前内屏和 4K 屏的弹窗宽度分别约为 474px 和 636px。
- 用 `tests/setup_monitors_test.sh`、`tests/display_events_test.sh`、`tests/polybar_helpers_test.sh` 模拟显示器与设备，不操作真实硬件。下面的 `hidpi` 模式还验证空标签、总览角标和弹层。

## 壁纸与图库

每个桌面版本携带一张默认壁纸。按 `Alt + Shift + W` 可同时浏览默认图和用户图库。首次从旧版更新时，在仓库执行一次 `make wallpapers`，会校验并导入扩展壁纸，将原来指向仓库的选择更新到图库。锁屏和显示器重新连接时会读取同一条选择记录。

图库位于 `${XDG_DATA_HOME:-$HOME/.local/share}/debian-desktop/wallpapers/`，由已保存版本共享。升级和回滚都不复制或清理图库。早于图库分离的版本使用旧选择器，在这些会话中可直接运行仓库的 `./wallpapers/select-wallpaper.sh` 访问完整图库。详见[静态和动态壁纸](../wallpapers/README.md)。

## 增量构建

`make build` 将 dwm、st、dmenu、Lumen 等拆成 12 个编译或安装单元。每个单元使用独立的临时 HOME。输入和上次一致、且上一份产物逐文件校验通过时输出 `REUSE`，否则输出 `BUILD`。只复用 `.build/prefix/` 中对应的文件，不从当前桌面或用户安装目录取程序。每次仍重新打包会话资源，最后统一检查清单并切换构建目录。

| 修改 | 预期范围 |
|---|---|
| 顶栏 Python 脚本、`picom.conf`、`picom/chatgpt.glsl` | 只更新会话文件 |
| `suckless/dwm/overview.h` | dwm |
| `suckless/dwm/panel.h` | dwm、顶栏原生库 |
| `picom/vendor/lumen/include/picom/dwm-motion.h` | dwm、st、dmenu、Lumen、Portal 和应用缩放模块 |

在 `scripts/build_cache.py` 中维护各单元的源码、生成器和共享头文件依赖。增加跨目录依赖时同时更新映射与 `tests/build_cache_test.py`。系统软件包清单、工具链、构建选项或 `.build/local.mk` 等环境指纹变化时，会保守地重新编译。直接替换同一路径下的自定义开发头文件或库后，可用 `make rebuild` 强制重建。固定版本上游输入仍由安装脚本校验。

## 版本管理

日常更新用 `make upgrade`，只验证代码用 `make verify`。升级要求 `~/.xinitrc` 已链接到当前仓库的 `x11/xinitrc`。遇到自定义入口时会停止并保留原文件。首次安装步骤见 [README](../README.md#首次安装到实际机器)。

`make verify` 总是运行脚本和原生检查、构建、默认桌面场景，忽略 `DESKTOP_TESTS` 子集。验证开始时使上次记录失效，全部成功后才写入 `.build/verified.json`。单独执行测试或基准不会生成发布凭据。`make upgrade` 对照 Git 提交、源码、完整构建清单、环境和产物检查本机记录，匹配时输出 `REUSE verify`，否则自动从完整验证开始。任何验证失败都会保留原来的登录版本。

| 操作 | 命令 |
| --- | --- |
| 测试、构建并选择新版本 | `make upgrade` |
| 查看下次启动的版本和已保存版本 | `make versions` |
| 回到当前选中版本的上一版 | `make rollback` |
| 切换到列表中的完整版本号 | `make rollback VERSION=版本号` |
| 恢复原安装模式 | `make rollback VERSION=checkout` |
| 查看当前桌面终端继承的程序目录 | `printenv DEBIAN_DESKTOP_PREFIX` |

### 切换与恢复

1. 构建器把程序、动态库、字体、默认壁纸及 Git 跟踪的会话脚本和配置打包到 `.build/prefix/`。验证覆盖本地修改，新加的运行文件需要纳入 Git 和 `scripts/build.py` 的 `RUNTIME` 清单。版本列表会标记构建时含工作区改动的版本。
2. 升级在 `~/.local/share/debian-desktop/releases/` 内复制并检查完整版本。每个目录含 `prefix/` 和 `manifest.json`。版本号由 Git 提交前缀和清单摘要组成。验证失败、发布中断或验证期间版本被其他操作切换，都不会覆盖原选择。重复发布相同的构建会复用现有版本。
3. 成功后原子替换 `current` 软链接。已启动的 dwm 进程继续使用本次登录确定的真实目录。下一次运行 `startx`、`dwm-left` 或 `dwm-right` 时，登录入口重新校验文件和链接，再启动选中的版本。GTK Portal 在服务启动时读取登录时记录的模块路径。已有对话框和服务不会被强制重启。
4. 若登录失败，在 TTY 进入仓库执行 `make rollback`，再用原来的启动命令登录。回滚只需读取当前清单和校验目标版本。即使当前二进制已损坏，仍可切换。若当前清单也损坏，先执行 `make versions`，再显式指定可用版本或 `VERSION=checkout`。

首次升级的前一版是 `checkout`，它使用原来的 `~/.local` 程序和仓库工作区脚本。若原来的 `~/.local/bin/dwm` 缺失或无法执行，回滚会停止并保留已选版本。升级保留所有已保存版本。回滚只切换打包的桌面文件，Git 工作区、登录入口、应用注册、Shell、系统软件包、个人设置、额外壁纸和用户数据仍由原位置管理。GitHub Actions 只在隔离环境验证，不发布到实机。

## 按需重载

升级或回滚后，`make reload` 只比较当前进程与已选的下次登录版本。工作区和 `.build/prefix/` 里的程序不会直接启动。命令不会自行执行升级或切换登录版本。

| 命令 | 作用 |
|---|---|
| `make reload` | 只查看变更计划 |
| `make reload APPLY=1` | 重载有变化的组，无变化时保持运行 |
| `make reload COMPONENT=lumen APPLY=1` | 只重载 Lumen，即使版本相同 |
| `make reload COMPONENT=panel APPLY=1` | 一起重载各屏顶栏和显示器监听，避免热插拔后重新使用旧顶栏 |
| `make reload COMPONENT=all APPLY=1` | 重载上述两组，保留 dwm、锁屏监听、KVM 监听和应用 |

执行前需有唯一的本地 dwm，多个会话用 `DISPLAY=:0` 指定。只允许已保存且校验通过的版本。dwm 与目标的协议摘要必须匹配；旧版本缺少摘要时需要两个版本的 dwm 程序完全相同。锁屏、会话不活跃、进程归属不明或不兼容时停止切换。原安装模式或无法确认兼容时请在下次正常登录后使用新版。

重载保留本次登录的显示器布局、字体及缩放环境，不调用亮度校准。顶栏弹层会关闭，合成器切换时可能短暂闪烁。重载只影响已确认的进程，随后核对桌面合成状态、顶栏、主屏组件和监听。若新进程未就绪，命令会尝试恢复刚才停止的原版本，报告恢复是否成功。若中途锁屏，则暂停进一步的进程操作，正常解锁后先用 `make doctor` 核对。修改 dwm、本次登录的启动环境或快捷键后，仍需下次登录完整生效。

## 在已安装依赖的机器上更新

以下单组件安装命令用于维护 `checkout` 模式，执行前先运行 `make verify`。它们会写入原安装目录，已保存的版本保持不变。

`scripts/install-randr.sh` 使用 `libxcb-randr0-dev`、`libxrandr-dev`、`libxnvctrl-dev`、`libxext-dev` 和 X11 开发头文件，依赖由 `scripts/prepare-desktop.sh` 管理。它将 `desktop-randr` 和 `hdmi-levels` 安装到 `~/.local/lib/debian-desktop/`。修改缩放阈值后同时重新编译 RandR 工具和应用缩放模块。

```sh
./scripts/install-suckless.sh
./scripts/install-picom.sh
./scripts/install-polybar.sh
./scripts/install-randr.sh
./scripts/install-portal-scale.sh
./scripts/install-app-scale-modules.sh
./scripts/install-fcitx5-scale.sh
./scripts/install-i3lock-color.sh
./scripts/deploy.sh --desktop
./scripts/check.sh --desktop
```

安装脚本把命令放在 `~/.local/bin`，把 `libdetails.so` 和 `libportal-scale.so` 放在 `~/.local/lib/debian-desktop`。`picom` 指向 `lumen-dwm-compositor`。suckless 在临时目录生成 `config.h`。Meson 的构建目录默认为 `~/.cache/debian-desktop/lumen`。桌面部署管理 X11、dwm、Lumen、Polybar、Dunst、锁屏和 CAVA 的链接，并刷新应用缩放入口。完整的 `prepare.sh` 还会安装系统依赖并配置开发环境。

## 快速检查

- 在桌面执行 `./scripts/check.sh --desktop` 核对入口、依赖和顶栏动态库。用 `readlink /proc/$(pgrep -u "$USER" -x dwm | head -1)/exe` 核对实际运行的窗口管理器。当前窗口可通过 `xprop _DWM_LUMEN_V1 _DWM_LUMEN_CLIENT_V1` 点击检查。
- `Alt + Shift + L` 手动锁屏和 `xss-lock` 挂起保护共用本次登录的 `lock-screen`。登录时异步预热背景。挂起时只读缓存，缓存不可用则采用深蓝底。密码验证由 i3lock-color 和系统 PAM 完成。
- 静置时，锁屏时钟每逢整分钟更新，输入反馈、验证转圈和进出动画仍独立刷新。更新锁屏和启动器后，下一次正常登录会让快捷键和挂起监听使用同一版本。
- 锁屏先完整覆盖桌面并取得键鼠控制，再用 580 毫秒依次显示时钟、日期和锁形图标。输入时立即切换到原生按键反馈。验证期间仅刷新圆环，失败时显示原有错误提示。只有 PAM 成功并完成清理后才播放 960 毫秒的解锁动画，先画出对勾并完整停留 480 毫秒，两圈柔光依次向外扩散。随后合成器用 160 毫秒淡出最后一帧。双屏使用同一时间进度，分别按内屏和 4K 屏的实际比例绘制。
- `make test` 使用离屏 Cairo 验证图标、旋转和波纹。构建后可运行 `make test-desktop DESKTOP_TESTS="lock lock-dual lock-hidpi sleep fallback"` 检查锁屏覆盖、淡入和挂起交接。真实密码验证仅由用户在本机进行。
- `lock-screen --preview "$HOME/.cache/lock-preview.png"` 只输出拼接后的双屏背景。时钟、日期和输入反馈由锁屏程序实时绘制。
- 查看 `~/.cache/picom/picom.log`、`~/.cache/polybar/<显示器名>.log` 和 `~/.cache/polybar/details.log`。设置了 XDG 缓存目录时按该路径查找。

## 性能基准

在 Debian 仓库中用普通用户执行。已有通过校验的当前构建时可以直接测量。

```sh
make build
make benchmark
ls .build/reports/benchmark/
```

每次成功运行在 `.build/reports/benchmark/` 保存一份带 UTC 时间和源码摘要的 JSON，并更新 `latest.json` 和便于阅读的 `latest.md`。下一次自动比较上次成功运行的中位数。要跨版本比较，可用 `make benchmark BASELINE=路径` 指定保存的 JSON。CPU 型号、可用核心数、Mesa 版本或指标格式不匹配时，自动对比会跳过旧记录，显式指定不兼容的报告则报错。源码、构建清单或产物不一致时测量失败，保留上次成功报告。

基准使用私有 Xvfb、临时 HOME、设备替身和 Mesa 软件渲染，保留桌面动画。计时结果只用于相近条件下的趋势比较，不能推算真实显卡的 60 Hz 掉帧率。报告保留每次采样、样本数、中位数和最近秩 P95。样本数少于 20 时，P95 通常就是该轮最大值。基准为零时不计算百分比变化。

| 场景 | 测量方法 |
|---|---|
| 空闲 | 连续三个 2 秒区间，统计 dwm、Lumen、两条顶栏及主屏组件的 CPU、RSS 合计和主线程自愿上下文切换次数。CPU 以一个核心为 100%，RSS 包含共享页，上下文切换仅用作活跃度参考 |
| 控制中心 | 从发送快捷键到时钟笔画可见，关闭后读取顶栏组件 RSS |
| 壁纸预览 | 用打包的加载函数解码默认图，连续切换临时图库后读取顶栏组件进程启动以来的 RSS 高水位，不应用壁纸 |
| 工作区 | 切换两组纯色测试窗口，记录目标颜色可见耗时，以及每次切换期间 Lumen 渲染起点之间的间隔 |
| 总览和拖动 | 6 个工作区共 12 个窗口，记录总览选框映射、四角覆盖面积、8 次松开鼠标至卡片位置变化通知的耗时和发生重绘的卡片数。位置通知早于归位动画结束 |

## 隔离测试

`make verify` 自动执行常规检查和关键桌面场景。构建器会先比较当前源码摘要和 `.build/manifest.json`，逐个校验可执行文件、动态库、脚本、链接和字体，再把同一份构建复制到私有测试目录。即使已安装的 dwm 可以使用，缺少构建产物也会失败。默认的 `release` 场景从临时用户的 `~/.xinitrc` 启动真实 dwm，切换版本后再打开 st，核对现有会话继续使用原版本。

```bash
make verify
make test-desktop-all
make test-desktop DESKTOP_TESTS="release motion transfer brightness apps hidpi panels portal quit chrome"
make test-desktop DESKTOP_TESTS="details dual grid stress glow opening meter cava"
make test-desktop DESKTOP_TESTS="lock lock-dual lock-hidpi sleep fallback"
```

每个桌面场景都会新建 Xvfb、临时 HOME 和 D-Bus 会话，使用 Mesa 软件渲染和 XTest。仅在隔离会话内关闭 Mesa 着色器磁盘缓存，避免退出时仍有缓存写入临时目录。禁用真实显示器配置、亮度写入、用户服务控制和输入法启动。锁屏测试不会输入密码或触发真实挂起。Chrome 仅使用临时资料目录，未安装时跳过。

`make test-desktop-all` 忽略 `DESKTOP_TESTS` 子集，逐个运行全部场景，遇到失败也继续收集后续结果，最后统一返回失败状态。默认关键场景保持首次失败就停止。GitHub Actions 在合并请求中运行关键场景，向 `main` 推送、推送 `v*` 标签和手动触发时运行全部场景，成功后测量性能。数值波动不阻止通过，场景失败或结果缺失会报错。

日志与汇总位于 `.build/reports/`。隔离桌面场景失败时，测试脚本会尝试在 `failures/` 下保存当时的虚拟桌面截图和相关日志末尾（每份最多 256 KiB）。若 X 服务本身未启动或已退出，可能只有日志。CI 仅上传测试报告、日志和隔离故障截图，保留 7 天。要主动保留成功场景的截图和诊断日志，可在构建成功后单独执行以下命令。

```bash
LAB_OUTPUT="$PWD/.build/frames/transfer" ./tests/desktop/run.sh transfer
```
