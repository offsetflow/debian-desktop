# Day-to-day tasks must never invoke prepare.sh or modify the live session.
.PHONY: help doctor build test test-desktop verify upgrade rollback versions wallpapers check-wallpapers
PYTHON := /usr/bin/python3 -B
# Optional paths to local toolchains or already verified upstream inputs.
-include .build/local.mk

help:
	@printf '%s\n' \
	  'make doctor        只读诊断安装、登录版本和当前桌面，JSON=1 输出 JSON' \
	  'make build         在 .build/prefix 构建桌面，记录版本与校验值' \
	  'make test          运行脚本、策略和原生组件测试' \
	  'make test-desktop  用本次构建运行 Xvfb 双屏测试，可指定 DESKTOP_TESTS' \
	  'make verify        运行以上全部必测项，不部署到用户目录' \
	  'make upgrade       验证成功后保存版本，下一次登录使用' \
	  'make versions      查看已保存的桌面版本和下一次登录的选择' \
	  'make rollback      回到上一版，可用 VERSION=版本号 或 VERSION=checkout' \
	  'make wallpapers    按需安装扩展壁纸，优先使用本地历史，缺图时联网' \
	  'make check-wallpapers  离线校验扩展壁纸，不修改文件'

doctor:
	@$(PYTHON) scripts/doctor.py $(if $(filter 1,$(value JSON)),--json)

wallpapers:
	$(PYTHON) scripts/wallpapers.py

check-wallpapers:
	$(PYTHON) scripts/wallpapers.py --check

build:
	$(PYTHON) scripts/build.py build

test:
	$(PYTHON) tests/run.py unit

test-desktop:
	$(PYTHON) tests/run.py desktop

# Only an explicit upgrade changes the next login. A desktop subset cannot
# replace verification. Do not interpolate a user-supplied version in a shell.
rollback: export DESKTOP_VERSION = $(if $(filter command line,$(origin VERSION)),$(value VERSION))
verify upgrade rollback versions:
	$(PYTHON) scripts/release.py $@
