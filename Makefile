# Day-to-day tasks must never invoke prepare.sh or modify the live session.
.PHONY: help status doctor build rebuild test test-desktop test-desktop-all benchmark verify upgrade reload rollback versions wallpapers check-wallpapers
PYTHON := /usr/bin/python3 -B
# Optional paths to local toolchains or already verified upstream inputs.
-include .build/local.mk

help:
	@printf '%s\n' \
	  'make status        只读对照仓库、下次登录和各运行进程的版本，JSON=1 输出 JSON' \
	  'make doctor        只读诊断安装、登录版本和当前桌面，JSON=1 输出 JSON' \
	  'make build         增量构建并校验桌面，更新 .build/prefix' \
	  'make rebuild       忽略上次的编译结果，完整重建' \
	  'make test          运行脚本、策略和原生组件测试' \
	  'make test-desktop  用本次构建运行 Xvfb 双屏测试，可指定 DESKTOP_TESTS' \
	  'make test-desktop-all  运行全部隔离桌面场景，包含锁屏、挂起和压力测试' \
	  'make benchmark     隔离双屏性能基准，BASELINE=报告路径 对比历史结果' \
	  'make verify        完整运行必测项并记录验证结果，不部署到用户目录' \
	  'make upgrade       复用匹配的完整验证或重新验证，再选择下次登录版本' \
	  'make reload        预览可重载项，显式 APPLY=1 才重载，COMPONENT=auto|lumen|panel|all' \
	  'make versions      查看已保存的桌面版本和下一次登录的选择' \
	  'make rollback      回到上一版，可用 VERSION=版本号 或 VERSION=checkout' \
	  'make wallpapers    按需安装扩展壁纸，优先使用本地历史，缺图时联网' \
	  'make check-wallpapers  离线校验扩展壁纸，不修改文件'

status doctor:
	@$(PYTHON) scripts/doctor.py $(if $(filter status,$@),--status) $(if $(filter 1,$(value JSON)),--json)

wallpapers:
	$(PYTHON) scripts/wallpapers.py

check-wallpapers:
	$(PYTHON) scripts/wallpapers.py --check

build rebuild:
	$(PYTHON) scripts/build.py $@

test:
	$(PYTHON) tests/run.py unit

test-desktop:
	$(PYTHON) tests/run.py desktop

test-desktop-all:
	$(PYTHON) tests/run.py desktop-all

benchmark: export BENCHMARK_BASELINE = $(value BASELINE)
benchmark:
	$(PYTHON) tests/benchmark.py

reload: export DESKTOP_RELOAD_APPLY = $(if $(filter command line,$(origin APPLY)),$(value APPLY))
reload: export DESKTOP_RELOAD_COMPONENT = $(if $(filter command line,$(origin COMPONENT)),$(value COMPONENT))
reload:
	@$(PYTHON) scripts/reload.py

# Only an explicit upgrade changes the next login. A desktop subset cannot
# replace verification. Do not interpolate a user-supplied version in a shell.
rollback: export DESKTOP_VERSION = $(if $(filter command line,$(origin VERSION)),$(value VERSION))
verify upgrade rollback versions:
	$(PYTHON) scripts/release.py $@
