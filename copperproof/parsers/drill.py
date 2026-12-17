"""Excellon 钻孔文件解析器（M48 头部 + T 刀表 + 坐标段）。

支持 M71/M72（mm/inch）、公/英制 TnC 刀径、G90、G85 槽孔告警、M30 结束。
坐标默认沿用 2.4 十进制格式；若文件含 FMAT/ICI 等少见指令会告警。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from .. import mm
from ..core.geometry import circle_poly

import klayout.db as db


@dataclass
class Hole:
    x: float      # mm
    y: float
    dia: float    # mm
    plated: bool = True


@dataclass
class DrillFile:
    name: str
    holes: list[Hole] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def region(self) -> db.Region:
        r = db.Region()
        for h in self.holes:
            r.insert(circle_poly(h.x, h.y, h.dia))
        return r


def parse_drill(path: str, plated: bool = True) -> DrillFile:
    name = os.path.basename(path)
    out = DrillFile(name)
    unit = 1.0
    fmt_dec = 4
    tools: dict[int, float] = {}
    cur_tool: int | None = None
    in_header = False
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip().rstrip(";")
            if not line:
                continue
            if line == "M48":
                in_header = True
                continue
            if line.startswith("M95"):
                in_header = False
                continue
            if line == "%":
                in_header = False
                continue
            if line in ("M30", "M00"):
                break
            if in_header or cur_tool is None:
                m = re.fullmatch(r"M7([12])", line)
                if m:
                    unit = 25.4 if m.group(1) == "2" else 1.0
                    continue
                if line.startswith(("METRIC", "INCH")):
                    unit = 25.4 if line.startswith("INCH") else 1.0
                    continue
                m = re.fullmatch(r"T(\d+)(?:F\d+)?(?:S\d+)?C([\d.]+)", line)
                if m:
                    tools[int(m.group(1))] = float(m.group(2)) * unit
                    continue
                if line.startswith(("FMAT", "ICI", "VER", "DETECT", "ATC", "TCST")):
                    out.warnings.append(f"{name}: 忽略头部指令 {line}")
                    continue
            m = re.fullmatch(r"T(\d+)", line)
            if m:
                cur_tool = int(m.group(1))
                if cur_tool not in tools:
                    out.warnings.append(f"{name}: T{cur_tool} 无刀径定义")
                continue
            if line.startswith("G85"):
                out.warnings.append(f"{name}: G85 槽孔不受支持，该行忽略: {line}")
                continue
            if line.startswith(("G90", "G05", "G00", "G01", "G04", "R", "M72", "M71")):
                continue
            mx = re.search(r"X([+-]?[\d.]+)", line)
            my = re.search(r"Y([+-]?[\d.]+)", line)
            if mx or my:
                def _c(tok: str | None) -> float:
                    if tok is None:
                        return 0.0
                    if "." in tok:
                        return float(tok) * unit
                    return int(tok) / (10 ** fmt_dec) * unit
                if cur_tool is None:
                    out.warnings.append(f"{name}: 未选刀即给坐标: {line}")
                    continue
                dia = tools.get(cur_tool)
                if dia is None:
                    continue
                x = _c(mx.group(1)) if mx else (out.holes[-1].x if out.holes else 0.0)
                y = _c(my.group(1)) if my else (out.holes[-1].y if out.holes else 0.0)
                out.holes.append(Hole(x, y, dia, plated))
                continue
            out.warnings.append(f"{name}: 忽略行: {line}")
    return out
