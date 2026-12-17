#!/usr/bin/env python
"""演示运行器：录屏时一键顺序播放完整故事线。

用法：python demo/run_demo.py [案例目录，缺省则现场生成到 cases/]
配合 docs/demo_script.md 的分镜与解说词使用。
"""

import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable


def run(args: list[str], expect: int | None = None):
    print(f"\n$ {' '.join(args)}")
    time.sleep(0.8)
    p = subprocess.run(args, cwd=ROOT)
    if expect is not None and p.returncode != expect:
        print(f"!! 退出码 {p.returncode}，预期 {expect}")
        sys.exit(2)
    time.sleep(1.2)


def main():
    cases = os.path.join(ROOT, "cases")
    if not os.path.isdir(cases):
        run([PY, "-m", "copperproof", "demo", "--out", "cases"], expect=0)

    print("\n" + "=" * 66)
    print("第一幕：黄金样例 —— 生产包与原理图 100% 等价")
    print("=" * 66)
    run([PY, "-m", "copperproof", "check", "cases/golden"], expect=0)

    print("\n" + "=" * 66)
    print("第二幕：0.15mm 发丝级断线 —— 开路定位到坐标")
    print("=" * 66)
    run([PY, "-m", "copperproof", "check", "cases/case1_open"], expect=1)

    print("\n" + "=" * 66)
    print("第三幕：SOIC 相邻脚连锡 —— 短路定位到锡桥中点")
    print("=" * 66)
    run([PY, "-m", "copperproof", "check", "cases/case2_short"], expect=1)

    print("\n" + "=" * 66)
    print("第四幕：一个电容转错 90° —— 整批板报废的元凶被当场锁定")
    print("=" * 66)
    run([PY, "-m", "copperproof", "check", "cases/case3_rotation"], expect=1)

    print("\n" + "=" * 66)
    print("第五幕：高压隔离忘了开槽 —— 爬电距离 2.0mm < 3.0mm 拦截")
    print("=" * 66)
    run([PY, "-m", "copperproof", "check", "cases/case4_creepage"], expect=1)

    print("\n报告入口：cases/<案例>/report/copperproof-report.html")
    print("（内嵌 SVG 可视化：顶层不透明、底层半透明，问题点红标）")


if __name__ == "__main__":
    main()
