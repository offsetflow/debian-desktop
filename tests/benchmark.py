#!/usr/bin/python3 -B
"""Repeatable local measurements against one verified, immutable build snapshot."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile

import run

sys.path.insert(0, str(run.ROOT/'scripts'))
import build

# Bump when sampling conditions or units change. Timing is descriptive, not
# a pass/fail budget across machines or an estimate of hardware refresh rate.
SCHEMA = 1
METRICS = {
    'idle_cpu': ('静置进程 CPU 合计', '%'),
    'idle_switches': ('静置主线程自愿切换', '次/s'),
    'idle_rss': ('静置进程 RSS 合计', 'MiB'),
    'hub_visible': ('控制中心可见响应', 'ms'),
    'hub_rss': ('关闭控制中心后组件 RSS', 'MiB'),
    'wall_decode': ('默认壁纸大图解码', 'ms'),
    'wall_peak': ('浏览壁纸后组件 RSS 高水位', 'MiB'),
    'tag_visible': ('工作区目标颜色可见', 'ms'),
    'tag_frame': ('切换期间 Lumen 渲染起点间隔', 'ms'),
    'overview_map': ('总览选框映射', 'ms'),
    'corner_area': ('选框四角面积占比', '%'),
    'drop_configure': ('松开鼠标至卡片归位通知', 'ms'),
    'drop_redrawn': ('换区时重绘的卡片数', '张'),
}


def environment():
    cpu = next((v.partition(':')[2].strip() for v in Path('/proc/cpuinfo').read_text().splitlines()
                if v.startswith('model name')), platform.machine())
    mesa = subprocess.run(['dpkg-query', '-W', '-f=${Version}', 'libgl1-mesa-dri'],
                          text=True, capture_output=True)
    return dict(display='Xvfb 1920x1080 + 3840x2160', renderer='Mesa software',
                mesa=mesa.stdout.strip(), arch=platform.machine(), cpu=cpu,
                available_cpus=len(os.sched_getaffinity(0)), threads=5)


def summarize(values):
    if (not isinstance(values, list) or not values or
            not all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in values)):
        raise ValueError('无效的性能样本')
    return dict(samples=values, median=round(statistics.median(values), 3),
                p95=sorted(values)[math.ceil(len(values)*.95)-1])


def read_baseline(path, env):
    ref = json.loads(path.read_text())
    if not isinstance(ref, dict) or ref.get('schema') != SCHEMA or ref.get('environment') != env:
        raise ValueError('基准报告版本或测量环境不同，不能直接比较')
    metrics = ref.get('metrics')
    if not isinstance(metrics, dict) or metrics.keys() != METRICS.keys():
        raise ValueError('基准报告指标不匹配')
    return dict(timestamp=ref['timestamp'], source_sha256=ref['source_sha256'],
                medians={key: summarize(metrics[key]['samples'])['median'] for key in METRICS})


def report(samples, baseline):
    if not isinstance(samples, dict) or samples.keys() != METRICS.keys():
        raise ValueError('场景未返回完整指标')
    metrics = {}
    for key, (label, unit) in METRICS.items():
        row = dict(label=label, unit=unit, **summarize(samples[key]))
        if baseline:
            old = baseline['medians'][key]
            row['baseline'] = old
            if old > 0:
                row['change_pct'] = round((row['median']/old-1)*100, 1)
        metrics[key] = row
    return metrics


def table(metrics):
    yield '| 指标 | 样本数 | 中位数 | P95 | 基准中位数 | 中位数变化 |'
    yield '|---|---:|---:|---:|---:|---:|'
    for k, (label, unit) in METRICS.items():
        row = metrics[k]
        n = len(row['samples'])
        base = f"{row['baseline']:g}" if 'baseline' in row else '—'
        change = f"{row['change_pct']:+.1f}%" if 'change_pct' in row else '—'
        p95 = f"{row['p95']:g}" if n > 1 else '—'
        yield f"| {label} ({unit}) | {n} | {row['median']:g} | {p95} | {base} | {change} |"


def main():
    if not sys.platform.startswith('linux'):
        raise RuntimeError('请在装有 Xvfb 的 Debian 环境执行 make build 和 make benchmark')
    env = environment()
    folder = run.REPORTS/'benchmark'
    latest = folder/'latest.json'
    explicit = os.getenv('BENCHMARK_BASELINE')
    ref = Path(explicit) if explicit else latest
    baseline = None
    if explicit or ref.is_file():
        try:
            baseline = read_baseline(ref, env)
        except (OSError, KeyError, ValueError, TypeError) as exc:
            if explicit:
                raise
            print(f'跳过上次对比，{exc}')
    with build.locked():
        build.verified_prefix()
        raw = build.MANIFEST.read_bytes()
    manifest = json.loads(raw)
    digest = sha256(raw).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    log = run.REPORTS/'benchmark.log'
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        path = Path(tmp)/'samples.json'
        rc = run.run([run.ROOT/'tests/desktop/run.sh', 'benchmark'], log,
                     extra={'LAB_BENCHMARK_FILE': str(path), 'DESKTOP_TEST_BUILD': digest})
        if rc:
            print('\n'.join(log.read_text(errors='replace').splitlines()[:32]), file=sys.stderr)
            raise RuntimeError(f'基准场景失败，退出码 {rc}，日志 {log}')
        metrics = report(json.loads(path.read_text()), baseline)
        now = datetime.now(timezone.utc)
        data = dict(schema=SCHEMA, timestamp=now.isoformat(), baseline=baseline,
                    environment=env, commit=manifest['commit'], source_sha256=manifest['source_sha256'],
                    dirty=bool(manifest['changes']), manifest_sha256=digest, metrics=metrics)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)+'\n')
        summary = Path(tmp)/'summary.md'
        summary.write_text(
            f"### 隔离双屏基准 · {env['display']} · {env['renderer']}\n\n"
            f"构建提交 `{manifest['commit'][:12]}`，源码摘要 `{data['source_sha256'][:12]}`。"
            "渲染间隔来自软件合成器，无法据此推算实屏掉帧率。\n\n"
            + '\n'.join(table(metrics)) + '\n')
        archive = folder/f"{now:%Y%m%dT%H%M%S.%fZ}-{data['source_sha256'][:12]}.json"
        with build.locked():
            if build.MANIFEST.read_bytes() != raw:
                raise ValueError('测量期间构建已变化，未更新报告')
            build.verified_prefix()
            # Keep the last successful report intact until both checks pass.
            archive.write_bytes(path.read_bytes())
            path.replace(latest)
            summary.replace(folder/'latest.md')
    print(f"隔离桌面 · {env['display']} · {env['renderer']} · 源码 {data['source_sha256'][:12]}")
    print(*table(metrics), sep='\n')
    print(f'报告 {archive}')


if __name__ == '__main__':
    try:
        main()
    except (OSError, KeyError, ValueError, TypeError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(f'benchmark: {exc}')
