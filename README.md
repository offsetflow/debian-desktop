# Debian Desktop

基于 Debian 13、X11 和 dwm 的个人桌面。仓库包含窗口管理器、终端、应用启动器、Lumen 合成器、Polybar 组件和混合 DPI 支持。

[桌面维护](docs/desktop.md) · [快捷键](KEYBINDINGS.md) · [壁纸图库](wallpapers/README.md) · [验证流程](.github/workflows/verify.yml)

## 开发和验证

已有构建依赖时，在仓库根目录以普通用户执行 `make verify`。这会测试工作区里的代码，包含还没提交的修改。当前登录的桌面、个人设置和已安装的程序保持原样。

| 命令 | 作用 |
| --- | --- |
| `make help` | 查看日常开发命令 |
| `make status` | 对照仓库、下次登录、当前 dwm、Lumen、顶栏和显示器监听的版本，支持 `JSON=1` |
| `make doctor` | [只读诊断](docs/desktop.md#只读诊断)当前会话、下次登录版本、显示器、代理和壁纸，支持 SSH 和 `JSON=1` |
| `make test` | 运行脚本、原生组件、设备模拟及策略测试，包含 C 编译和独立 Xvfb 检查 |
| `make build` | 增量编译变化的模块，重新打包会话文件，校验后更新 `.build/prefix/` 和清单 |
| `make rebuild` | 忽略上一次的编译结果，从头构建全部模块 |
| `make test-desktop` | 核对源码和构建产物，启动隔离桌面并执行关键场景 |
| `make test-desktop-all` | 用同一份构建跑全部桌面场景，包含锁屏、模拟挂起和压力测试 |
| `make benchmark` | 在隔离的 1080p + 4K 双屏上[测量性能并对比历史报告](docs/desktop.md#性能基准) |
| `make verify` | 依次执行测试、构建和桌面验证，任何必测阶段失败都会返回非零状态 |
| `make upgrade` | 复用匹配的本机完整验证或重新验证，成功后保存版本并选为下次登录版本 |
| `make reload` | 只预览当前会话与已选版本的差异，显式加 `APPLY=1` 才[执行重载](docs/desktop.md#按需重载) |
| `make versions` | 查看下次登录的版本、各版本的前一版及校验状态 |
| `make rollback` | 校验并选择上一版，无需联网或重新编译 |
| `make wallpapers` | 按需补齐 132 张扩展壁纸，优先使用本地历史 |
| `make check-wallpapers` | 离线校验用户图库中的扩展壁纸 |

在一个干净的 Debian 13 环境中，可以先安装开发依赖。这个清单不包含内核和 NVIDIA 驱动。只跑第一组测试时可把 `--ci-packages` 换成 `--test-packages`。

```bash
sudo apt-get update
packages=$(bash scripts/prepare-desktop.sh --ci-packages)
sudo apt-get install --no-install-recommends $packages
make verify
```

首次构建需要访问固定版本的 i3lock-color、Fcitx5、xwinwrap 和符号字体。离线构建可在未纳入 Git 的 `.build/local.mk` 中用 `export` 设置本机路径。`I3LOCK_COLOR_SOURCE_ROOT` 指向含固定提交源码仓库的父目录，`FCITX5_TARBALL`、`XWINWRAP_SOURCE` 和 `SYMBOLS_FONT_FILE` 分别指向源码包、C 文件和字体文件。上游版本及校验值由各安装脚本核对。

## 复现一个问题

例如验证窗口从内屏移回 4K 外屏后能否铺满工作区。

```bash
make build
make test-desktop DESKTOP_TESTS="transfer chrome"
```

- `transfer` 覆盖双屏布局、普通浮窗、铺满工作区的窗口以及 FlClash 入口。`chrome` 使用独立的临时资料目录和空白页，未安装 Google Chrome 时显示 `SKIP`。
- 默认还会验证版本切换、亮度事件、应用缩放、顶栏与通知、GTK 文件选择器和退出确认。需要其他场景时参见[隔离测试](docs/desktop.md#隔离测试)。
- `.build/manifest.json` 记录 Git 提交、工作区变化、源码摘要、组件版本和产物校验值。源码变更、文件缺失或内容被替换都会阻止测试。可运行 `make build` 重新构建。
- `.build/reports/` 保存各项日志与 JSON 报告。桌面场景失败时会尽量在隔离会话关闭前保存截图和日志。GitHub Actions 对合并请求运行关键场景，对 `main`、`v*` 标签和手动验证运行全部场景和性能基准。测试报告保留 7 天。

Xvfb 使用软件渲染和模拟设备。真实的 HDMI 链路、驱动色彩输出、休眠唤醒和密码验证需在目标设备上单独验收。

## 首次安装到实际机器

实机启动脚本使用 `~/workspace/personal/debian-desktop`。首次安装前审阅 [prepare.sh](prepare.sh) 和 [桌面依赖](scripts/prepare-desktop.sh)，确认内核、显卡驱动和用户环境适合这台设备。完整安装会修改系统软件包、用户链接和登录 Shell。

```bash
mkdir -p ~/workspace/personal
git clone --depth 1 --no-tags https://github.com/offsetflow/debian-desktop.git ~/workspace/personal/debian-desktop
cd ~/workspace/personal/debian-desktop
./prepare.sh
./scripts/check.sh --desktop
```

从 TTY 运行 `startx` 或 `dwm-right` 启动桌面，外屏放在左侧时使用 `dwm-left`。

## 可选壁纸

默认壁纸随代码发布，安装、测试、登录和升级都不会下载扩展图库。上面的浅克隆只取当前版本，完整 Git 历史仍包含原图。已有仓库可直接更新，历史对象会保留。

需要原来的 132 张图片时运行 `make wallpapers`。也可把个人图片放到 `~/.local/share/debian-desktop/wallpapers/`，按 `Alt + Shift + W` 选择。目录遵循 `XDG_DATA_HOME`。详见[壁纸管理与迁移](wallpapers/README.md)。

## 更新与恢复

在已安装的机器上，以桌面用户进入仓库。只想测试时用 `make verify`。要在下次登录使用当前代码，执行 `make upgrade`。若刚刚通过完整验证且提交、源码、环境和产物仍匹配，升级会复用验证结果。缺少有效记录时自动重新验证。`make status` 可预览是否能复用。升级保留现有的 `~/.local/bin` 和正在运行的会话。

希望立即使用新版顶栏或合成器时，先用 `make reload` 检查计划。确认后 `make reload APPLY=1` 只切换有变化且协议兼容的部分。顶栏或画面可能短暂闪烁，dwm 本体和已打开的应用保持运行。

如果新版启动失败，在 TTY 中执行以下命令。回滚不依赖 `.build/` 目录。

```sh
cd ~/workspace/personal/debian-desktop
make versions
make rollback
startx
```

首次回滚会恢复 `checkout` 模式，使用原有安装文件和工作区脚本。也可用 `make rollback VERSION=版本号` 选择已保存的版本。完整操作与恢复边界见[版本管理](docs/desktop.md#版本管理)。
