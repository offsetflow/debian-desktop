#!/bin/sh
# Only an explicit selection with a successful menu exit grants permission.
# Esc, timeout, a missing menu or a failed keyboard grab always cancel.
set -eu

cancel='取消'
confirm='退出桌面'
choice=$(printf '%s\n' "$cancel" "$confirm" |
    timeout 15s dmenu -no-cursor -m "$1" -l 2 -p '退出桌面？请先保存所有工作') || exit 1
[ "$choice" = "$confirm" ]
