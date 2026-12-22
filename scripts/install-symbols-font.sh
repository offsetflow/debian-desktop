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
if [[ -n ${SYMBOLS_FONT_FILE:-} ]]; then
    cp -- "$SYMBOLS_FONT_FILE" "$temporary"
else
    curl --fail --location --retry 3 --proto '=https' \
        https://raw.githubusercontent.com/ryanoasis/nerd-fonts/v3.4.0/patched-fonts/NerdFontsSymbolsOnly/SymbolsNerdFontMono-Regular.ttf \
        --output "$temporary"
fi
printf '%s  %s\n' f0f624d9b474bea1662cf7e862d44aebe1ae1f6c7f9cb7a0ca5d0e5ac9561c60 "$temporary" | sha256sum -c -
fc-scan "$temporary" >/dev/null
install -Dm644 "$temporary" "$font_file"
fc-cache -f "$font_dir"
