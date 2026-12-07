#!/usr/bin/env bash
set -euo pipefail

# 只安装图标字体，供 Polybar 的 Debian 默认应用图标使用。
font_dir="$HOME/.local/share/fonts/NerdFontsSymbolsOnly"
font_file="$font_dir/SymbolsNerdFontMono-Regular.ttf"
if [[ -f "$font_file" ]]; then
    fc-cache -f "$font_dir"
    exit 0
fi

temporary=$(mktemp)
trap 'rm -f "$temporary"' EXIT
curl --fail --location --retry 3 \
    https://github.com/ryanoasis/nerd-fonts/raw/refs/tags/v3.4.0/patched-fonts/NerdFontsSymbolsOnly/SymbolsNerdFontMono-Regular.ttf \
    --output "$temporary"
fc-scan "$temporary" >/dev/null
install -Dm644 "$temporary" "$font_file"
fc-cache -f "$font_dir"
