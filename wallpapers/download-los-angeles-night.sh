#!/usr/bin/env bash
set -euo pipefail
# 相同素材 UUID F5804DD6-5963-40DA-9FA0-39C0C6E6DEF9 的 Apple 原生
# 1080p H.264 版本，避免下载及解码 macOS 的 4K/240fps 版本。
data_dir="${XDG_DATA_HOME:-$HOME/.local/share}/debian-desktop/wallpapers"
url=https://sylvan.apple.com/Videos/comp_LA_A011_C003_DGRN_LNFIX_STAB_v57_SDR_PS_20181002_SDR_2K_AVC.mov
mkdir -p "$data_dir"
if [[ ! -s "$data_dir/los-angeles-night.mp4" ]]; then
    curl --fail --location --retry 3 --continue-at - "$url" -o "$data_dir/los-angeles-night-original.mov"
    # 无损换容器，不重新编码；完整下载并处理成功后才替换最终文件。
    ffmpeg -nostdin -y -i "$data_dir/los-angeles-night-original.mov" \
        -an -c:v copy -movflags +faststart "$data_dir/los-angeles-night.part.mp4"
    mv "$data_dir/los-angeles-night.part.mp4" "$data_dir/los-angeles-night.mp4"
fi
