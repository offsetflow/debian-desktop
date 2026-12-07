# 壁纸

静态壁纸继续使用 `select-wallpaper.sh` 选择；选择图片会停止动态壁纸。

洛杉矶夜景动态壁纸：

```sh
./scripts/install-xwinwrap.sh
./wallpapers/download-los-angeles-night.sh
./wallpapers/live-wallpaper.sh on
```

新增纽约夜景并切换：

```sh
./wallpapers/download-new-york-night.sh
./wallpapers/live-wallpaper.sh on new-york-night
```

切回洛杉矶：`./wallpapers/live-wallpaper.sh on los-angeles-night`。

`on` 启用并记住选择，下次 startx 自动恢复；`off` 停止并恢复上次静态壁纸；
`stop` 仅停止本次播放。重复启动不会创建多个播放器。

视频来自 Apple 的 Los Angeles Night 和 New York Night 航拍素材，版权属于原作者。
视频和转换产物放在 `${XDG_DATA_HOME:-~/.local/share}/debian-desktop/wallpapers/`，
状态和日志分别在 XDG state/runtime 目录，不加入仓库。
播放器由用户级 systemd 瞬态服务管理，每块屏幕一个实例。
安装所需的 mpv、FFmpeg、util-linux 和 X11 编译依赖由 prepare.sh 管理。
下载脚本获取同一素材的 Apple 原生 1080p H.264 版本，无损换容器并保持原始时长；播放器尝试硬件解码。
每个显示器单独填充同一视频；显示器布局改变后可执行 `off` 再 `on`。
