"""物理网表 ⇆ 原理图网表 图等价比对。

判据（划分等价）：两个网表把同一引脚集合划分成相同的等价类。
- 开路：同一原理图网络的引脚被打散到多个物理网络 → 报告岛间最近点间隙坐标。
- 短路：同一物理网络中的引脚属于多个原理图网络 → 报告涉事焊盘坐标与岛包围盒。
- 脱铜：焊盘未落任何铜皮（PAD_OFF_COPPER），单独成类。
坐标定位：开路用 sized 膨胀二分求两岛最小间隙及最近点中点；短路报告
最小连接岛中心与涉事引脚坐标。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import klayout.db as db

from .. import dbu_to_mm
from ..core.geometry import region_distance
from ..parsers.schematic import Schematic
from .netlist import PhysNet, PhysNetlist


@dataclass
class Issue:
    kind: str                     # 'OPEN' | 'SHORT' | 'PAD_OFF_COPPER' | 'PIN_MISSING'
    nets: list[str]               # 涉及原理图网络名
    pins: list[str]
    x: float | None = None        # 定位坐标 mm
    y: float | None = None
    gap_mm: float | None = None   # 开路间隙
    detail: str = ""


@dataclass
class CompareResult:
    equivalent: bool
    issues: list[Issue] = field(default_factory=list)
    phys_nets: int = 0
    sch_nets: int = 0
    pins_checked: int = 0
    warnings: list[str] = field(default_factory=list)


def _gap_point(a: db.Region, b: db.Region) -> tuple[db.Point, int]:
    """返回两岛最近点近似中点与最小间隙(dbu)。双方各膨胀一半间隙，
    相交小块的中心即间隙中点（避免恰好相切时交为零面积）。"""
    d = region_distance(a, b)
    touch = a.sized(d // 2 + 2) & b.sized(d - d // 2 + 2)
    if touch.is_empty():
        touch = a.sized(d + 2) & b.sized(2)
    if touch.is_empty():
        bb = (a.bbox() + b.bbox()).center()
        return db.Point(bb.x, bb.y), d
    return touch.bbox().center(), d


def compare(phys: PhysNetlist, sch: Schematic) -> CompareResult:
    res = CompareResult(equivalent=True, phys_nets=len(phys.nets),
                        sch_nets=len(sch.nets))
    p_net_of = phys.pin_net()                     # "U1.3" -> pid
    net_by_pid = {n.pid: n for n in phys.nets}
    sch_pin_net = sch.pin_net()
    warnings: list[str] = list(phys.warnings)

    sch_pins = set(sch_pin_net)
    phys_pins = set(p_net_of)

    # 原理图引脚在生产包中无对应焊盘
    for pin in sorted(sch_pins - phys_pins):
        res.issues.append(Issue("PIN_MISSING", [sch_pin_net[pin]], [pin],
                                detail="原理图引脚在坐标文件/铜皮中无对应焊盘"))

    # 开路：同一 sch 网络被拆到多个 phys 网络
    pins_checked = 0
    for snet, pins in sorted(sch.nets.items()):
        pids: dict[int, list[str]] = {}
        for pin in pins:
            if pin in p_net_of:
                pids.setdefault(p_net_of[pin], []).append(pin)
                pins_checked += 1
        if len(pids) <= 1:
            continue
        groups = sorted(pids.items(), key=lambda kv: -len(kv[1]))
        main_pid, main_pins = groups[0]
        main_region = net_by_pid[main_pid].region()
        for pid, lost_pins in groups[1:]:
            other_region = net_by_pid[pid].region()
            pt, gap = _gap_point(main_region, other_region)
            res.issues.append(Issue(
                "OPEN", [snet], lost_pins,
                x=dbu_to_mm(pt.x), y=dbu_to_mm(pt.y), gap_mm=dbu_to_mm(gap),
                detail=(f"网络 {snet} 断裂：{'/'.join(main_pins)} 与 "
                        f"{'/'.join(lost_pins)} 分属不同铜皮，"
                        f"最近间隙 {dbu_to_mm(gap):.3f} mm")))

    # 短路：同一 phys 网络含多个 sch 网络的引脚
    for net in phys.nets:
        snets: dict[str, list[str]] = {}
        for p in net.pins:
            key = f"{p.ref}.{p.pin}"
            if key in sch_pin_net:
                snets.setdefault(sch_pin_net[key], []).append(key)
        if len(snets) <= 1:
            continue
        pins = [k for v in snets.values() for k in v]
        # 定位：取分属不同网络、坐标最近的一对焊盘，中点即桥接点近似
        import math
        best_pair = None
        best_d = float("inf")
        anchors = [(p, sch_pin_net.get(f"{p.ref}.{p.pin}")) for p in net.pins]
        for i in range(len(anchors)):
            for j in range(i + 1, len(anchors)):
                (pa, na), (pb, nb) = anchors[i], anchors[j]
                if na and nb and na != nb:
                    dd = math.hypot(pa.x - pb.x, pa.y - pb.y)
                    if dd < best_d:
                        best_d = dd
                        best_pair = ((pa.x + pb.x) / 2, (pa.y + pb.y) / 2)
        if best_pair:
            px, py = best_pair
        else:
            c = net.region().bbox().center()
            px, py = dbu_to_mm(c.x), dbu_to_mm(c.y)
        res.issues.append(Issue(
            "SHORT", sorted(snets), pins,
            x=px, y=py, gap_mm=None,
            detail=(f"铜皮桥接 {'/'.join(sorted(snets))}：引脚 "
                    f"{'/'.join(pins)} 被同一铜皮连通")))

    # 脱铜
    for net in phys.nets:
        for p in net.pins:
            if not p.on_copper:
                res.issues.append(Issue(
                    "PAD_OFF_COPPER", [sch_pin_net.get(f"{p.ref}.{p.pin}", "?")],
                    [f"{p.ref}.{p.pin}"], x=p.x, y=p.y,
                    detail=f"焊盘 ({p.x:.3f},{p.y:.3f}) 未落在铜皮上"))

    res.pins_checked = pins_checked
    res.warnings = warnings
    res.equivalent = not any(i.kind in ("OPEN", "SHORT") for i in res.issues)
    return res
