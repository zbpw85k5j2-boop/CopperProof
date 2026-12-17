"""贴片坐标文件 (Pick & Place CSV) 与 BOM 解析。

坐标文件列名兼容嘉立创/常见厂牌：Designator|RefDes、Mid X|X|PosX、
Mid Y|Y|PosY、Rotation|Rot、Layer|Side。单位 mm。
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field


@dataclass
class Placement:
    ref: str
    x: float          # mm
    y: float
    rotation: float   # deg, 逆时针
    layer: str        # 'T' | 'B'
    footprint: str = ""
    value: str = ""


_ALIASES = {
    "ref": ["designator", "refdes", "ref", "part", "comment"],
    "x": ["mid x", "x", "posx", "mid-x", "ref x"],
    "y": ["mid y", "y", "posy", "mid-y", "ref y"],
    "rotation": ["rotation", "rot", "rotate"],
    "layer": ["layer", "side", "tb", "top/bottom"],
    "footprint": ["footprint", "package", "pattern"],
    "value": ["value", "comment", "description"],
}


def _sniff(text: str) -> tuple[list[str], list[list[str]]]:
    first = text.splitlines()[0] if text.splitlines() else ""
    dialect = csv.Sniffer().sniff(first, delimiters=",;\t")
    rows = list(csv.reader(io.StringIO(text), dialect))
    rows = [r for r in rows if any(c.strip() for c in r)]
    return rows[0], rows[1:]


def _colmap(header: list[str]) -> dict[str, int]:
    lower = [h.strip().lower() for h in header]
    out: dict[str, int] = {}
    for key, names in _ALIASES.items():
        for n in names:
            if n in lower:
                out[key] = lower.index(n)
                break
    return out


def parse_pnp(path: str) -> list[Placement]:
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        header, rows = _sniff(f.read())
    cm = _colmap(header)
    missing = [k for k in ("ref", "x", "y", "rotation") if k not in cm]
    if missing:
        raise ValueError(f"{path}: 坐标文件缺少列 {missing}，表头为 {header}")

    def get(row, key, default=""):
        i = cm.get(key)
        return row[i].strip() if i is not None and i < len(row) else default

    out: list[Placement] = []
    for row in rows:
        layer = get(row, "layer", "T").upper()
        out.append(Placement(
            ref=get(row, "ref"),
            x=float(get(row, "x")),
            y=float(get(row, "y")),
            rotation=float(get(row, "rotation")) % 360.0,
            layer="B" if layer.startswith("B") else "T",
            footprint=get(row, "footprint"),
            value=get(row, "value"),
        ))
    return out


@dataclass
class BomLine:
    ref: str
    value: str
    footprint: str
    lcsc: str = ""


def parse_bom(path: str) -> list[BomLine]:
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        header, rows = _sniff(f.read())
    lower = [h.strip().lower() for h in header]

    def idx(*names: str) -> int | None:
        for n in names:
            if n in lower:
                return lower.index(n)
        return None

    i_ref = idx("designator", "refdes", "ref")
    i_val = idx("value", "comment")
    i_fp = idx("footprint", "package")
    i_lcsc = idx("lcsc", "lcsc part", "lcsc part number")
    if i_ref is None:
        raise ValueError(f"{path}: BOM 缺少 Designator 列")
    out: list[BomLine] = []
    for row in rows:
        def g(i):
            return row[i].strip() if i is not None and i < len(row) else ""
        for ref in [r.strip() for r in g(i_ref).split(",")]:
            if ref:
                out.append(BomLine(ref, g(i_val), g(i_fp), g(i_lcsc)))
    return out
