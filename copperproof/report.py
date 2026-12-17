"""核验报告：JSON（机器可读，CI 消费）+ 单文件 HTML（内嵌 SVG 可视化）。

SVG 视图叠加：各铜层岛（按物理网络着色）、钻孔、开路间隙红线、
短路位置红叉、旋转偏置橙色警示框、爬电相遇点蓝标。
"""

from __future__ import annotations

import html
import json
from dataclasses import asdict
from datetime import datetime, timezone

import klayout.db as db

from . import dbu_to_mm
from .core.compare import CompareResult
from .core.creepage import CreepageReport
from .core.netlist import PhysNetlist
from .core.rotation import RotationReport

PALETTE = ["#4caf50", "#2196f3", "#ff9800", "#9c27b0", "#00bcd4",
           "#8bc34a", "#e91e63", "#795548", "#607d8b", "#cddc39"]


def build_svg(phys: PhysNetlist, compare: CompareResult,
              rotation: RotationReport, creepage: CreepageReport,
              drills_region: db.Region, scale: float = 16.0) -> str:
    if phys.islands:
        box = db.Box()
        for isl in phys.islands:
            box += isl.bbox()
    else:
        box = db.Box(0, 0, 100000, 100000)
    pad = 2.0 * scale
    w = dbu_to_mm(box.width()) * scale + 2 * pad
    h = dbu_to_mm(box.height()) * scale + 2 * pad
    # svg 的 y 轴向下，翻转并平移使板包围盒左上落在 (pad, pad)
    ox = pad - dbu_to_mm(box.left) * scale
    oy = pad + dbu_to_mm(box.top) * scale

    def X(x_dbu: float) -> float:
        return dbu_to_mm(x_dbu) * scale + ox

    def Y(y_dbu: float) -> float:
        return oy - dbu_to_mm(y_dbu) * scale

    def path_of(poly: db.Polygon) -> str:
        parts: list[str] = []
        pts = [f"{X(p.x):.2f},{Y(p.y):.2f}" for p in poly.each_point_hull()]
        if pts:
            parts.append("M" + " L".join(pts) + " Z")
        for hi in range(poly.holes()):
            pts = [f"{X(p.x):.2f},{Y(p.y):.2f}" for p in poly.each_point_hole(hi)]
            if pts:
                parts.append("M" + " L".join(pts) + " Z")
        return " ".join(parts)

    out: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.0f}" height="{h:.0f}" '
        f'viewBox="0 0 {w:.0f} {h:.0f}" style="background:#101418">']
    layer_opacity = {"top": "0.85", "bottom": "0.45"}
    for i, net in enumerate(phys.nets):
        color = PALETTE[i % len(PALETTE)]
        for isl in net.islands:
            op = layer_opacity.get(isl.layer, "0.7")
            for poly in isl.region.each():
                out.append(f'<path d="{path_of(poly)}" fill="{color}" '
                           f'fill-opacity="{op}" fill-rule="evenodd"/>')
    for poly in drills_region.each():
        cx = X(poly.bbox().center().x)
        cy = Y(poly.bbox().center().y)
        r = dbu_to_mm(poly.bbox().width()) * scale / 2
        out.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{max(r,1.5):.2f}" '
                   f'fill="#0a0a0a" stroke="#888" stroke-width="0.6"/>')
    for iss in compare.issues:
        if iss.x is None or iss.y is None:
            continue
        px, py = X(iss.x * 10000), Y(iss.y * 10000)
        if iss.kind == "OPEN":
            out.append(f'<line x1="{px-8}" y1="{py-8}" x2="{px+8}" y2="{py+8}" '
                       f'stroke="#ff1744" stroke-width="2.5"/>'
                       f'<line x1="{px-8}" y1="{py+8}" x2="{px+8}" y2="{py-8}" '
                       f'stroke="#ff1744" stroke-width="2.5"/>'
                       f'<text x="{px+10}" y="{py-6}" fill="#ff1744" font-size="11">'
                       f'OPEN {html.escape("/".join(iss.nets))}</text>')
        elif iss.kind == "SHORT":
            out.append(f'<rect x="{px-7}" y="{py-7}" width="14" height="14" '
                       f'fill="none" stroke="#ff1744" stroke-width="2.5"/>'
                       f'<text x="{px+10}" y="{py-6}" fill="#ff1744" font-size="11">'
                       f'SHORT {html.escape("/".join(iss.nets))}</text>')
        elif iss.kind == "PAD_OFF_COPPER":
            out.append(f'<circle cx="{px}" cy="{py}" r="6" fill="none" '
                       f'stroke="#ff9100" stroke-width="2"/>')
    for f in rotation.findings:
        px, py = X(f.x * 10000), Y(f.y * 10000)
        out.append(f'<rect x="{px-14}" y="{py-14}" width="28" height="28" '
                   f'fill="none" stroke="#ff9100" stroke-width="2" '
                   f'stroke-dasharray="4,3" transform="rotate({f.offset:.0f} {px} {py})"/>'
                   f'<text x="{px+16}" y="{py}" fill="#ff9100" font-size="11">'
                   f'ROT {f.ref} {f.offset:+.0f}°</text>')
    for r in creepage.results:
        if r.meet_x is None or r.meet_y is None:
            continue
        px, py = X(r.meet_x * 10000), Y(r.meet_y * 10000)
        color = "#00e5ff" if r.passed else "#ff1744"
        label = f'爬电 {r.creepage_mm:.2f}mm' if r.creepage_mm is not None else '爬电 ∞'
        out.append(f'<circle cx="{px}" cy="{py}" r="5" fill="none" '
                   f'stroke="{color}" stroke-width="2"/>'
                   f'<text x="{px+8}" y="{py+4}" fill="{color}" font-size="10">'
                   f'{label}</text>')
    out.append("</svg>")
    return "".join(out)


def build_json(design: str, compare: CompareResult,
               rotation: RotationReport, creepage: CreepageReport) -> dict:
    return {
        "tool": "copperproof",
        "design": design,
        "time": datetime.now(timezone.utc).isoformat(),
        "verdict": {
            "netlist_equivalent": compare.equivalent,
            "rotation_ok": not rotation.findings,
            "creepage_ok": creepage.passed,
            "pass": compare.equivalent and not rotation.findings and creepage.passed,
        },
        "stats": {
            "phys_nets": compare.phys_nets,
            "schematic_nets": compare.sch_nets,
            "pins_checked": compare.pins_checked,
            "components_checked": rotation.checked,
        },
        "issues": [asdict(i) for i in compare.issues],
        "rotation_findings": [asdict(f) for f in rotation.findings],
        "rotation_indeterminate": rotation.indeterminate,
        "creepage": [
            {"a": r.rule.a, "b": r.rule.b, "layer": r.layer,
             "clearance_mm": round(r.clearance_mm, 4),
             "creepage_mm": None if r.creepage_mm is None else round(r.creepage_mm, 4),
             "required_clearance_mm": r.required_clearance_mm,
             "required_creepage_mm": r.required_creepage_mm,
             "passed": r.passed,
             "meet": [r.meet_x, r.meet_y]}
            for r in creepage.results],
        "warnings": compare.warnings + rotation.warnings + creepage.warnings,
    }


def build_html(design: str, data: dict, svg: str) -> str:
    v = data["verdict"]
    banner_color = "#1b5e20" if v["pass"] else "#b71c1c"
    banner_text = "PASS · 生产包与原理图全等价" if v["pass"] else "FAIL · 检出致命差异，禁止投板"

    def rows(items, cols):
        trs = []
        for it in items:
            tds = "".join(f"<td>{html.escape(str(c(it)))}</td>" for c in cols)
            trs.append(f"<tr>{tds}</tr>")
        return "\n".join(trs)

    issue_rows = rows(data["issues"], [
        lambda i: i["kind"], lambda i: "/".join(i["nets"]),
        lambda i: "/".join(i["pins"]),
        lambda i: "-" if i["x"] is None else f"({i['x']:.3f}, {i['y']:.3f})",
        lambda i: "-" if i["gap_mm"] is None else f"{i['gap_mm']:.3f}",
        lambda i: i["detail"]])
    rot_rows = rows(data["rotation_findings"], [
        lambda f: f["ref"], lambda f: f["footprint"],
        lambda f: f"{f['reported']:.0f}°", lambda f: f"{f['best']:.0f}°",
        lambda f: f"{f['offset']:+.0f}°",
        lambda f: f"({f['x']:.3f}, {f['y']:.3f})", lambda f: f["evidence"]])
    cree_rows = rows(data["creepage"], [
        lambda r: f"{r['a']}/{r['b']}", lambda r: r["layer"],
        lambda r: f"{r['clearance_mm']:.3f} (≥{r['required_clearance_mm']:.2f})",
        lambda r: ("∞(完全隔离)" if r["creepage_mm"] is None
                   else f"{r['creepage_mm']:.3f}") + f" (≥{r['required_creepage_mm']:.2f})",
        lambda r: "PASS" if r["passed"] else "FAIL"])
    warn_items = "".join(f"<li>{html.escape(w)}</li>" for w in data["warnings"])
    indet = "".join(f"<li>{html.escape(s)}</li>" for s in data["rotation_indeterminate"])

    return f"""<!DOCTYPE html>
<html lang="zh"><head><meta charset="utf-8">
<title>铜证 CopperProof 报告 — {html.escape(design)}</title>
<style>
body{{font-family:'Segoe UI',system-ui,sans-serif;background:#0d1117;color:#c9d1d9;margin:2em}}
.banner{{padding:1em 1.5em;border-radius:8px;color:#fff;font-size:1.4em;font-weight:700;background:{banner_color}}}
table{{border-collapse:collapse;margin:1em 0;width:100%}}
th,td{{border:1px solid #30363d;padding:.4em .7em;text-align:left;font-size:.92em}}
th{{background:#161b22}}h2{{margin-top:1.6em;border-bottom:1px solid #30363d;padding-bottom:.3em}}
code{{background:#161b22;padding:.1em .4em;border-radius:4px}}
.stat{{display:inline-block;margin:.4em 1.2em .4em 0}}
</style></head><body>
<h1>铜证 CopperProof · 生产包全等价核验报告</h1>
<p>设计：<code>{html.escape(design)}</code>　生成时间：{data['time']}</p>
<div class="banner">{banner_text}</div>
<h2>统计</h2>
<div>
<span class="stat">物理网络 <b>{data['stats']['phys_nets']}</b></span>
<span class="stat">原理图网络 <b>{data['stats']['schematic_nets']}</b></span>
<span class="stat">核验引脚 <b>{data['stats']['pins_checked']}</b></span>
<span class="stat">核验器件 <b>{data['stats']['components_checked']}</b></span>
</div>
<h2>一、网表等价性（开路/短路）</h2>
<table><tr><th>类型</th><th>网络</th><th>引脚</th><th>定位坐标(mm)</th>
<th>间隙(mm)</th><th>说明</th></tr>
{issue_rows or '<tr><td colspan="6">无差异 —— 物理网表与原理图 100% 等价</td></tr>'}
</table>
<h2>二、贴片旋转角核验</h2>
<table><tr><th>位号</th><th>封装</th><th>坐标角度</th><th>推断角度</th>
<th>偏置</th><th>坐标(mm)</th><th>证据</th></tr>
{rot_rows or '<tr><td colspan="7">所有器件旋转角与铜皮/网表一致</td></tr>'}
</table>
{f'<p>不可判定（对称器件）：</p><ul>{indet}</ul>' if indet else ''}
<h2>三、高压隔离爬电/间隙</h2>
<table><tr><th>网络对</th><th>层</th><th>电气间隙(mm)</th><th>爬电距离(mm)</th>
<th>判定</th></tr>
{cree_rows or '<tr><td colspan="5">未配置爬电规则</td></tr>'}
</table>
<h2>四、可视化（顶层不透明 / 底层半透明）</h2>
{svg}
<h2>告警</h2>
<ul>{warn_items or '<li>无</li>'}</ul>
</body></html>"""
