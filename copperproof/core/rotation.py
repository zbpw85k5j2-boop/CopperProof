"""贴片旋转角核验：坐标文件 × 封装库 × 反向网表 三方互证。

对每个器件，在候选角度 {0,90,180,270} 下用封装 0° 基准计算焊盘绝对位置，
逐角度打分：
  pads_off     —— 焊盘未落任何铜皮的数量（转 90° 的典型特征）
  net_mismatch —— 焊盘落在铜皮上、但该铜皮的电气网络与该引脚原理图
                  网络不一致的数量（转 180° 极性反转的典型特征）
若坐标文件给定角度 R 的得分差于另一角度 θ*，判定旋转偏置 (θ*−R) mod 360。
对称器件（各角度得分一致）不可判定时明确报告 INDETERMINATE，不猜。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import klayout.db as db

from ..core.geometry import rect_poly, rotate_pt
from ..parsers.footprint import FootprintLib
from ..parsers.pnp import Placement
from ..parsers.schematic import Schematic
from .netlist import Island, PhysNetlist

CANDIDATES = (0.0, 90.0, 180.0, 270.0)


@dataclass
class RotationFinding:
    ref: str
    footprint: str
    reported: float          # 坐标文件角度
    best: float              # 推断角度
    offset: float            # (best - reported) % 360
    x: float
    y: float
    evidence: str
    polarized: bool


@dataclass
class RotationReport:
    findings: list[RotationFinding] = field(default_factory=list)
    indeterminate: list[str] = field(default_factory=list)
    checked: int = 0
    warnings: list[str] = field(default_factory=list)


def check_rotations(placements: list[Placement], fplib: FootprintLib,
                    phys: PhysNetlist, sch: Schematic) -> RotationReport:
    rep = RotationReport()
    sch_pin_net = sch.pin_net()
    uid2pid: dict[int, int] = {}
    for net in phys.nets:
        for isl in net.islands:
            uid2pid[isl.uid] = net.pid
    # phys pid -> 该铜皮上引脚所属原理图网络（取首个；短路由比对模块另行报告）
    pid2schname: dict[int, str] = {}
    for net in phys.nets:
        for p in net.pins:
            name = sch_pin_net.get(f"{p.ref}.{p.pin}")
            if name:
                pid2schname.setdefault(net.pid, name)

    layer_islands: dict[str, list[Island]] = {}
    for isl in phys.islands:
        layer_islands.setdefault(isl.layer, []).append(isl)

    for plc in placements:
        fp = fplib.get(plc.footprint)
        if fp is None:
            rep.warnings.append(f"{plc.ref}: 封装 {plc.footprint} 不在库中，跳过旋转核验")
            continue
        if not fp.pads:
            continue
        target = "top" if plc.layer == "T" else "bottom"
        islands = layer_islands.get(target, [])
        scores: dict[float, tuple[int, int, list[str]]] = {}
        for theta in CANDIDATES:
            pads_off = 0
            mismatch = 0
            notes: list[str] = []
            for pad in fp.pads:
                dx, dy = rotate_pt(pad.x, pad.y, theta)
                ax, ay = plc.x + dx, plc.y + dy
                pregion = db.Region(rect_poly(ax, ay, pad.w, pad.h, rot_deg=theta))
                hit: Island | None = None
                for isl in islands:
                    if not (isl.region & pregion).is_empty():
                        hit = isl
                        break
                expect = sch_pin_net.get(f"{plc.ref}.{pad.name}")
                if hit is None:
                    pads_off += 1
                    notes.append(f"pad{pad.name} 脱铜")
                else:
                    actual = pid2schname.get(uid2pid.get(hit.uid))
                    if expect and actual and expect != actual:
                        mismatch += 1
                        notes.append(f"pad{pad.name} 期望{expect}实为{actual}")
            scores[theta] = (pads_off, mismatch, notes)

        rep.checked += 1
        reported = plc.rotation % 360.0
        r_score = scores.get(reported)
        if r_score is None:
            rep.warnings.append(
                f"{plc.ref}: 坐标角度 {reported}° 非 90 倍数，仅按候选集比对")
            r_score = min(scores.values(), key=lambda s: (s[0], s[1]))
        best_theta = min(CANDIDATES, key=lambda t: (scores[t][0], scores[t][1]))
        best_score = scores[best_theta]
        if (best_score[0], best_score[1]) < (r_score[0], r_score[1]):
            offset = ((best_theta - reported + 180.0) % 360.0) - 180.0
            evidence = "；".join(r_score[2]) or "当前角度得分劣于推断角度"
            rep.findings.append(RotationFinding(
                ref=plc.ref, footprint=plc.footprint, reported=reported,
                best=best_theta, offset=offset, x=plc.x, y=plc.y,
                evidence=(f"按坐标角度 {reported}°：脱铜 {r_score[0]}、"
                          f"网络不符 {r_score[1]}（{evidence}）；"
                          f"按 {best_theta}° 全部吻合"),
                polarized=fp.polarized))
        elif len({(s[0], s[1]) for s in scores.values()}) == 1:
            rep.indeterminate.append(
                f"{plc.ref}: 四角度表现一致（对称焊盘），旋转不可判定")
    return rep
