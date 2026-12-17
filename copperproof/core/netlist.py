"""铜皮连通性网表重建。

算法：
1. 各铜层 Gerber 合并（merge 语义）→ 连通岛枚举：merged Region 中每个
   多边形即一个电气岛（边接触/重叠即导通）。
2. 金属化孔（钻孔 ∩ 各层铜岛）跨层并岛 → 并查集。
3. 贴片焊盘（坐标文件 × 封装库 0° 基准旋转平移）∩ 所在层铜岛 →
   物理网络挂引脚锚点。
输出：物理网络集合，每个网络含引脚锚点（含坐标）、构成岛、层信息。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import klayout.db as db

from ..core.geometry import circle_poly, rect_poly, rotate_pt
from ..parsers.drill import DrillFile
from ..parsers.footprint import FootprintLib
from ..parsers.gerber import GerberLayer
from ..parsers.pnp import Placement


class UnionFind:
    def __init__(self) -> None:
        self.parent: dict[int, int] = {}

    def find(self, x: int) -> int:
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


@dataclass
class Island:
    layer: str                 # 层名, e.g. 'top', 'bottom'
    index: int                 # 层内序号
    region: db.Region          # 单岛
    uid: int = -1              # 全局 id

    def bbox(self) -> db.Box:
        return self.region.bbox()


@dataclass
class PinAnchor:
    ref: str
    pin: str
    x: float                   # mm
    y: float
    on_copper: bool = True


@dataclass
class PhysNet:
    pid: int
    pins: list[PinAnchor] = field(default_factory=list)
    islands: list[Island] = field(default_factory=list)

    @property
    def name(self) -> str:
        return f"PHY#{self.pid}"

    def region(self) -> db.Region:
        r = db.Region()
        for isl in self.islands:
            r += isl.region
        return r


@dataclass
class PhysNetlist:
    nets: list[PhysNet]
    islands: list[Island]              # 全部岛（含无引脚岛）
    warnings: list[str] = field(default_factory=list)

    def pin_net(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for net in self.nets:
            for p in net.pins:
                out[f"{p.ref}.{p.pin}"] = net.pid
        return out


def extract_islands(layer: GerberLayer, start_uid: int) -> list[Island]:
    merged = layer.region.merged()
    out: list[Island] = []
    for i, poly in enumerate(merged.each()):
        isl = Island(layer.name, i, db.Region(poly), uid=start_uid + i)
        out.append(isl)
    return out


def build_phys_netlist(copper_layers: list[GerberLayer],
                       drills: list[DrillFile],
                       placements: list[Placement],
                       fplib: FootprintLib) -> PhysNetlist:
    warnings: list[str] = []
    islands: list[Island] = []
    uid = 0
    for layer in copper_layers:
        layer_islands = extract_islands(layer, uid)
        islands.extend(layer_islands)
        uid += len(layer_islands)
        warnings.extend(layer.warnings)

    uf = UnionFind()
    by_uid = {isl.uid: isl for isl in islands}

    # 1) 层内天然连通（每个岛自身即一个连通体）
    for isl in islands:
        uf.find(isl.uid)

    # 2) 金属化孔跨层并岛
    for drill in drills:
        warnings.extend(drill.warnings)
        for hole in drill.holes:
            if not hole.plated:
                continue
            hr = db.Region(circle_poly(hole.x, hole.y, hole.dia))
            touched = [isl for isl in islands
                       if not (isl.region & hr).is_empty()]
            for a, b in zip(touched, touched[1:]):
                uf.union(a.uid, b.uid)

    # 3) 贴片焊盘挂锚点
    pad_owner: dict[tuple[str, str], int] = {}   # (ref,pin) -> island uid
    anchors_by_uid: dict[int, list[PinAnchor]] = {}
    for plc in placements:
        fp = fplib.get(plc.footprint)
        if fp is None:
            warnings.append(f"{plc.ref}: 封装 {plc.footprint or '(未填)'} 不在库中，跳过锚点")
            continue
        target_layer = "top" if plc.layer == "T" else "bottom"
        for pad in fp.pads:
            dx, dy = rotate_pt(pad.x, pad.y, plc.rotation)
            ax, ay = plc.x + dx, plc.y + dy
            pad_poly = rect_poly(ax, ay, pad.w, pad.h, rot_deg=plc.rotation)
            pad_region = db.Region(pad_poly)
            hit: Island | None = None
            for isl in islands:
                if isl.layer != target_layer:
                    continue
                if not (isl.region & pad_region).is_empty():
                    hit = isl
                    break
            anchor = PinAnchor(plc.ref, pad.name, ax, ay, on_copper=hit is not None)
            if hit is None:
                warnings.append(
                    f"{plc.ref}.{pad.name}: 焊盘({ax:.3f},{ay:.3f}) 未落在 "
                    f"{target_layer} 层任何铜皮上")
            else:
                pad_owner[(plc.ref, pad.name)] = hit.uid
                anchors_by_uid.setdefault(hit.uid, []).append(anchor)

    # 4) 汇总物理网络
    groups: dict[int, list[Island]] = {}
    for isl in islands:
        groups.setdefault(uf.find(isl.uid), []).append(isl)

    nets: list[PhysNet] = []
    for pid, members in sorted(groups.items()):
        net = PhysNet(pid=pid, islands=members)
        for isl in members:
            net.pins.extend(anchors_by_uid.get(isl.uid, []))
        nets.append(net)
    return PhysNetlist(nets=nets, islands=islands, warnings=warnings)
