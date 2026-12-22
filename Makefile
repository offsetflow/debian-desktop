# Day-to-day tasks must never invoke prepare.sh or modify the live session.
.PHONY: help build test test-desktop verify
PYTHON := /usr/bin/python3 -B
# Optional paths to local toolchains or already verified upstream inputs.
-include .build/local.mk

help:
	@printf '%s\n' \
	  'make build         在 .build/prefix 构建桌面，记录版本与校验值' \
	  'make test          运行脚本、策略和原生组件测试' \
	  'make test-desktop  用本次构建运行 Xvfb 双屏测试，可指定 DESKTOP_TESTS' \
	  'make verify        运行以上全部必测项，不部署到用户目录'

build:
	$(PYTHON) scripts/build.py build

test:
	$(PYTHON) tests/run.py unit

test-desktop:
	$(PYTHON) tests/run.py desktop

# Keep stages ordered even with make -j. A custom subset cannot replace verification.
verify:
	$(MAKE) test
	$(MAKE) build
	$(MAKE) test-desktop DESKTOP_TESTS=
