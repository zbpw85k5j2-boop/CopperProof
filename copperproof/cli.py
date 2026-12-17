"""铜证 CopperProof 命令行入口。

用法：
  copperproof check <生产包目录> [--out 报告目录] [--creepage-step 0.05]
  copperproof demo  --out <目录>          # 生成黄金样例 + 3 个注入错误案例

生产包目录内含 copperproof.json 清单：
{
  "design": "BLINKY-555",
  "copper": {"top": "gerber/top.gtl", "bottom": "gerber/bottom.gbl"},
  "drills": ["drill/pth.drl"],
  "pnp": "asm/pnp.csv", "bom": "asm/bom.csv",
  "netlist": "design/netlist.json",       # 或 .eprj3
  "footprints": "design/footprints.json",
  "slots": "gerber/slot.gm1"              # 可选，挖槽/铣槽层
}
退出码：0 = 全等价 PASS，1 = 检出致命差异 FAIL，2 = 输入错误。
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import klayout.db as db

from .core.compare import compare
from .core.creepage import measure_creepage
from .core.netlist import build_phys_netlist
from .core.rotation import check_rotations
from .parsers.drill import parse_drill
from .parsers.footprint import FootprintLib
from .parsers.gerber import parse_gerber
from .parsers.pnp import parse_bom, parse_pnp
from .parsers.schematic import load_schematic
from .report import build_html, build_json, build_svg


def _load_manifest(fab_dir: str) -> dict:
    path = os.path.join(fab_dir, "copperproof.json")
    if not os.path.isfile(path):
        raise SystemExit(f"错误：{fab_dir} 内无 copperproof.json 清单")
    with open(path, "r", encoding="utf-8") as f:
        m = json.load(f)
    m["_dir"] = fab_dir
    return m


def run_check(fab_dir: str, out_dir: str, creepage_step: float = 0.05) -> int:
    m = _load_manifest(fab_dir)
    base = m["_dir"]

    def p(*parts: str) -> str:
        return os.path.join(base, *parts)

    copper = []
    for layer in ("top", "bottom"):
        if layer in m.get("copper", {}):
            gl = parse_gerber(p(m["copper"][layer]))
            gl.name = layer
            copper.append(gl)
    drills = [parse_drill(p(d)) for d in m.get("drills", [])]
    slots = parse_gerber(p(m["slots"])).region if m.get("slots") else db.Region()
    placements = parse_pnp(p(m["pnp"]))
    if m.get("bom"):
        parse_bom(p(m["bom"]))  # BOM 解析校验，供交叉核对扩展
    sch = load_schematic(p(m["netlist"]))
    fplib = FootprintLib.load(p(m["footprints"]))

    phys = build_phys_netlist(copper, drills, placements, fplib)
    cmp_res = compare(phys, sch)
    rot_res = check_rotations(placements, fplib, phys, sch)
    cree_res = measure_creepage(phys, sch.pin_net(), sch.creepage_rules,
                                slots, step_mm=creepage_step)

    data = build_json(m.get("design", "unknown"), cmp_res, rot_res, cree_res)
    drills_region = db.Region()
    for d in drills:
        drills_region += d.region()
    svg = build_svg(phys, cmp_res, rot_res, cree_res, drills_region)
    html_doc = build_html(m.get("design", "unknown"), data, svg)

    os.makedirs(out_dir, exist_ok=True)
    json_path = os.path.join(out_dir, "copperproof-report.json")
    html_path = os.path.join(out_dir, "copperproof-report.html")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(html_doc)

    v = data["verdict"]
    print(f"[copperproof] 设计 {m.get('design','?')}: "
          f"等价={'PASS' if v['netlist_equivalent'] else 'FAIL'} "
          f"旋转={'PASS' if v['rotation_ok'] else 'FAIL'} "
          f"爬电={'PASS' if v['creepage_ok'] else 'FAIL'} "
          f"=> {'PASS' if v['pass'] else 'FAIL'}")
    for iss in data["issues"]:
        loc = (f" @ ({iss['x']:.3f},{iss['y']:.3f})mm" if iss["x"] is not None else "")
        gap = (f" 间隙{iss['gap_mm']:.3f}mm" if iss["gap_mm"] is not None else "")
        print(f"  [{iss['kind']}] {'/'.join(iss['nets'])} "
              f"{'/'.join(iss['pins'])}{loc}{gap}")
    for f_ in data["rotation_findings"]:
        print(f"  [ROTATION] {f_['ref']} 坐标 {f_['reported']:.0f}° "
              f"推断 {f_['best']:.0f}° 偏置 {f_['offset']:+.0f}°")
    for r in data["creepage"]:
        cree = "∞" if r["creepage_mm"] is None else f"{r['creepage_mm']:.3f}"
        print(f"  [CREEPAGE] {r['a']}/{r['b']}@{r['layer']} "
              f"间隙{r['clearance_mm']:.3f}(≥{r['required_clearance_mm']:.2f}) "
              f"爬电{cree}(≥{r['required_creepage_mm']:.2f}) "
              f"{'PASS' if r['passed'] else 'FAIL'}")
    print(f"[copperproof] 报告: {html_path}")
    return 0 if v["pass"] else 1


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(prog="copperproof",
                                 description="铜证 CopperProof — 生产包全等价核验引擎")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="核验一个生产包目录")
    c.add_argument("fab_dir")
    c.add_argument("--out", default=None, help="报告输出目录（默认 <fab_dir>/report）")
    c.add_argument("--creepage-step", type=float, default=0.05,
                   help="爬电波前步长 mm（默认 0.05）")
    d = sub.add_parser("demo", help="生成黄金样例 + 3 个注入错误案例")
    d.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    if args.cmd == "check":
        out = args.out or os.path.join(args.fab_dir, "report")
        try:
            return run_check(args.fab_dir, out, args.creepage_step)
        except (ValueError, FileNotFoundError, KeyError) as e:
            print(f"[copperproof] 输入错误: {e}", file=sys.stderr)
            return 2
    if args.cmd == "demo":
        from .fixtures.golden import make_demo
        make_demo(args.out)
        print(f"[copperproof] 演示案例已生成到 {args.out}")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
