# 壁纸

## 静态壁纸

按 `Alt + Shift + W` 打开图片选择器，按 `Shift + Q` 使用当前图片。也可在仓库根目录运行 `./wallpapers/select-wallpaper.sh`。选中静态图会停止动态壁纸，取消选择保留当前状态。

默认图 `wallhaven-o5zmwm_1920x1080.png` 随桌面版本发布，离线可用。个人图片放在 `${XDG_DATA_HOME:-$HOME/.local/share}/debian-desktop/wallpapers/`，选择器读取这个目录第一层的 PNG、JPEG、GIF 和 WebP 文件。文件名可以包含空格，请勿使用换行符。视频不会混入静态列表。

### 恢复或迁移扩展图库

在仓库根目录按需运行以下命令。

| 命令 | 用途 |
| --- | --- |
| `make wallpapers` | 补齐 132 张扩展壁纸，完整原图约 283 MiB |
| `make check-wallpapers` | 离线检查全部原图的 SHA-256，不写入文件 |
| `./scripts/wallpapers.py --offline` | 仅从本地 Git 历史恢复缺少的图片 |

工具优先从分离前的 [Git 快照](https://github.com/offsetflow/debian-desktop/tree/f243ccff6f84d0d5af763f2ef810e33e54050177/wallpapers) 读取。浅克隆缺少原图时，`make wallpapers` 会在临时 Git 仓库按需取回缺失文件。临时目录在命令结束时清理，代码仓库不会因此保留图片对象。

新增文件全部通过 [gallery.sha256](gallery.sha256) 校验后才放入图库。相同文件会复用，内容不同的同名文件或软链接会原样保留并报错。请先将冲突文件另存为不同名称再重试。已选中的原图库图片会更新到新路径，动态壁纸开关和用户自选的其他图片保持原样。

## 动态壁纸

在仓库根目录运行以下命令启用洛杉矶夜景。

```sh
./scripts/install-xwinwrap.sh
./wallpapers/download-los-angeles-night.sh
./wallpapers/live-wallpaper.sh on
```

运行以下命令下载并切换到纽约夜景。

```sh
./wallpapers/download-new-york-night.sh
./wallpapers/live-wallpaper.sh on new-york-night
```

用 `./wallpapers/live-wallpaper.sh on los-angeles-night` 切回洛杉矶。

个人 MP4 也可以放入用户图库，例如 `city-4k.mp4`。运行 `./wallpapers/live-wallpaper.sh on city-4k` 即可静音循环播放。名称只用英文字母、数字、下划线和短横线，调用时省略 `.mp4`。为兼容仍在运行的旧版桌面，选择记录首行保留上次内置壁纸，第二行记录个人视频。切回内置壁纸时恢复为单行。

双屏分辨率不同时，可在同一目录另放一份 `city-4k.1920x1080.mp4`。1080p 屏优先播放这个副本，减少显存占用。没有匹配副本的屏幕使用原文件。

`on` 启用并记住选择，下次 startx 自动恢复。`off` 停止并恢复上次静态壁纸。
`stop` 仅停止本次播放。重复启动不会创建多个播放器。

两段预设视频来自 Apple 的 Los Angeles Night 和 New York Night 航拍素材，版权属于原作者。
视频和转换产物放在 `${XDG_DATA_HOME:-$HOME/.local/share}/debian-desktop/wallpapers/`，
状态和日志分别在 XDG state/runtime 目录，不加入仓库。
播放器由用户级 systemd 瞬态服务管理，每块屏幕一个实例。
安装所需的 mpv、FFmpeg、util-linux 和 X11 编译依赖由 prepare.sh 管理。
下载脚本获取同一素材的 Apple 原生 1080p H.264 版本，无损换容器并保持原始时长。播放器尝试硬件解码。
每个显示器单独填充同一视频。显示器布局改变后可执行 `off` 再 `on`。
