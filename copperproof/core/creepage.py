"""高压隔离区挖槽后的爬电距离测量。

- 电气间隙 (clearance)：两网络铜皮的最小直线距离，sized 膨胀二分。
- 爬电距离 (creepage)：沿板面绕行挖槽的最短路径长度。采用形态学波前
  扩展：源网络区域按步长 δ 膨胀，挖槽区域为障碍，首触目标网络时的
  累计膨胀量即爬电近似值；相遇点坐标用于报告定位。
判定依据 IEC 60950/60601 类安规间距表，由规则给出 min_mm。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import klayout.db as db

from .. import dbu_to_mm, mm
from ..core.geometry import region_distance, wavefront_distance
from ..parsers.schematic import CreepageRule
from .netlist import PhysNetlist


@dataclass
class CreepageResult:
    rule: CreepageRule
    layer: str
    clearance_mm: float
    creepage_mm: float | None      # None = 挖槽完全隔离，视为无穷大
    required_clearance_mm: float
    required_creepage_mm: float
    passed: bool
    meet_x: float | None = None
    meet_y: float | None = None


@dataclass
class CreepageReport:
    results: list[CreepageResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(r.passed for r in self.results)


def measure_creepage(phys: PhysNetlist, sch_net_of_pin: dict[str, str],
                     rules: list[CreepageRule], slots: db.Region,
                     step_mm: float = 0.05) -> CreepageReport:
    rep = CreepageReport()
    # sch 网络名 -> 各层铜皮
    net_regions: dict[str, dict[str, db.Region]] = {}
    for net in phys.nets:
        names = {sch_net_of_pin.get(f"{p.ref}.{p.pin}") for p in net.pins}
        names.discard(None)
        for name in names:
            layer_map = net_regions.setdefault(name, {})
            for isl in net.islands:
                cur = layer_map.setdefault(isl.layer, db.Region())
                cur += isl.region

    for rule in rules:
        ra = net_regions.get(rule.a, {})
        rb = net_regions.get(rule.b, {})
        if not ra or not rb:
            rep.warnings.append(
                f"爬电规则 {rule.a}/{rule.b}: 有一侧网络未在铜皮中出现，跳过")
            continue
        layers = sorted(set(ra) & set(rb))
        if not layers:
            rep.warnings.append(
                f"爬电规则 {rule.a}/{rule.b}: 两网络无共同层，按空气间隙无限大处理")
            continue
        for layer in layers:
            a, b = ra[layer], rb[layer]
            clear_dbu = region_distance(a, b)
            wf = wavefront_distance(a, b, slots, mm(step_mm))
            clearance_mm = dbu_to_mm(clear_dbu)
            if wf.meet_point_dbu is None:
                creepage_mm = None  # 挖槽完全隔离，爬电距离视为无穷大
                passed = clearance_mm >= rule.min_clearance_mm
                meet = None
            else:
                creepage_mm = dbu_to_mm(wf.distance_dbu)
                passed = (creepage_mm >= rule.min_creepage_mm
                          and clearance_mm >= rule.min_clearance_mm)
                meet = wf.meet_point_dbu
            rep.results.append(CreepageResult(
                rule=rule, layer=layer,
                clearance_mm=clearance_mm, creepage_mm=creepage_mm,
                required_clearance_mm=rule.min_clearance_mm,
                required_creepage_mm=rule.min_creepage_mm,
                passed=passed,
                meet_x=dbu_to_mm(meet[0]) if meet else None,
                meet_y=dbu_to_mm(meet[1]) if meet else None))
    return rep
