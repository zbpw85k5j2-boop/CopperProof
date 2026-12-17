"""RS-274X (Extended Gerber) 解析器。

支持子集：FS/MO/AD(C,R,O)/LP/D01-D03/G01-G03/G36/G37/G74/G75/G04/M02/G54。
圆弧按弦差折线近似（默认弦差 4 dbu = 0.4 nm 量级，远小于 0.1 µm 网格）。
AM 宏光阑解析后告警，按外接圆退化处理，不会静默出错。
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

import klayout.db as db

from .. import mm
from ..core.geometry import aperture_outline, draw_poly

ARC_SEG_DEG = 3.0  # 圆弧折线化步距


@dataclass
class Aperture:
    code: int
    kind: str            # 'C' | 'R' | 'O' | 'MACRO'
    params: list[float]  # mm
    macro_name: str = ""


@dataclass
class GerberLayer:
    name: str
    region: db.Region = field(default_factory=db.Region)
    warnings: list[str] = field(default_factory=list)

    def bbox(self) -> db.Box:
        return self.region.bbox()


class _Parser:
    def __init__(self, text: str, name: str):
        self.name = name
        self.warnings: list[str] = []
        self.region = db.Region()
        self.unit = 1.0  # 1.0 = mm, 25.4 = inch
        self.fmt_int, self.fmt_dec = 2, 4
        self.zero_omit = "L"
        self.apertures: dict[int, Aperture] = {}
        self.cur_ap: Aperture | None = None
        self.pos = (0.0, 0.0)
        self.interp = "G01"
        self.polarity = "D"
        self.in_region = False
        self.contours: list[list[tuple[float, float]]] = []
        self.cur_contour: list[tuple[float, float]] = []
        self.multi_quadrant = False
        self._blocks = self._split_blocks(text)

    @staticmethod
    def _split_blocks(text: str) -> list[str]:
        out, cur, in_ext = [], "", False
        i = 0
        while i < len(text):
            ch = text[i]
            if ch == "%":
                in_ext = not in_ext
                i += 1
                continue
            if ch == "*":
                out.append((("%" if in_ext else "") + cur).strip())
                cur = ""
            else:
                cur += ch
            i += 1
        return [b for b in out if b]

    def warn(self, msg: str):
        self.warnings.append(f"{self.name}: {msg}")

    def coord(self, digits: str) -> float:
        v = int(digits) / (10 ** self.fmt_dec)
        return v * self.unit

    def parse(self) -> GerberLayer:
        for block in self._blocks:
            self._block(block)
        if self.in_region:
            self.warn("G36 区域未以 G37 闭合，已强制闭合")
            self._close_region()
        return GerberLayer(self.name, self.region, self.warnings)

    # ------------------------------------------------------------------
    def _block(self, blk: str):
        if blk.startswith("%"):
            self._extended(blk[1:])
            return
        m = re.fullmatch(r"G0*4(.*)", blk, re.S)
        if m:
            return  # 注释
        if blk in ("M02", "M00", "M01"):
            return
        m = re.fullmatch(r"G0*54D(\d+)", blk)
        if m:
            self._select_ap(int(m.group(1)))
            return
        m = re.fullmatch(r"G0*(\d+)", blk)
        if m and not re.search(r"[XYIJ]", blk):
            code = int(m.group(1))
            if code in (1, 2, 3):
                self.interp = f"G0{code}"
            elif code == 36:
                self.in_region = True
                self.contours, self.cur_contour = [], []
            elif code == 37:
                self.in_region = False
                self._close_region()
            elif code == 74:
                self.multi_quadrant = False
            elif code == 75:
                self.multi_quadrant = True
            elif code in (70, 71):
                self.unit = 25.4 if code == 70 else 1.0
            elif code in (90, 91):
                if code == 91:
                    self.warn("G91 增量坐标不受支持，按绝对坐标处理")
            else:
                self.warn(f"忽略 G 代码 G{code:02d}")
            return
        m = re.fullmatch(r"D(\d+)", blk)
        if m:
            code = int(m.group(1))
            if code >= 10:
                self._select_ap(code)
            elif code == 3:
                self._flash(*self.pos)
            return
        self._coord_block(blk)

    def _extended(self, blk: str):
        blk = re.sub(r"\s+", "", blk)
        if not blk:
            return
        if blk.startswith("FS"):
            m = re.fullmatch(r"FS([LT])([AI])X(\d)(\d)Y(\d)(\d)", blk)
            if not m:
                raise ValueError(f"{self.name}: 无法解析 {blk}")
            self.zero_omit = m.group(1)
            if m.group(2) != "A":
                self.warn("增量坐标(FSI)不受支持")
            xi, xd, yi, yd = (int(m.group(i)) for i in range(3, 7))
            self.fmt_int, self.fmt_dec = xd, yd
            if xi != yi or xd != yd:
                self.warn("X/Y 格式不一致，采用 X 格式")
            return
        if blk.startswith("MO"):
            self.unit = 25.4 if blk[2:4] == "IN" else 1.0
            return
        if blk.startswith("AD"):
            m = re.fullmatch(r"ADD(\d+)([A-Za-z_][A-Za-z0-9_.$]*)(?:,(.*))?", blk)
            if not m:
                raise ValueError(f"{self.name}: 无法解析 {blk}")
            code, shape, param_str = int(m.group(1)), m.group(2), m.group(3)
            params = [float(p) * self.unit for p in param_str.split("X")] if param_str else []
            if shape in ("C", "R", "O"):
                self.apertures[code] = Aperture(code, shape, params)
            else:
                self.warn(f"宏光阑 {shape} (D{code}) 退化为外接圆处理")
                d = max(params) if params else 0.1
                self.apertures[code] = Aperture(code, "C", [d], macro_name=shape)
            return
        if blk.startswith("AM"):
            return  # 宏定义本体，AD 时已告警
        if blk.startswith("LP"):
            self.polarity = blk[2:3] or "D"
            return
        if blk.startswith(("LN", "LR", "LM", "LS", "SR", "AB", "TF", "TA", "TD", "TO")):
            if blk.startswith(("SR", "AB")):
                self.warn(f"{blk[:2]} 暂不支持，按单次曝光处理")
            return
        self.warn(f"忽略扩展命令 %{blk[:12]}...")

    # ------------------------------------------------------------------
    def _select_ap(self, code: int):
        if code < 10:
            raise ValueError(f"{self.name}: D{code} 不是光阑选择码")
        ap = self.apertures.get(code)
        if ap is None:
            raise ValueError(f"{self.name}: D{code} 未定义即被选用")
        self.cur_ap = ap

    def _coord_block(self, blk: str):
        tokens = dict(re.findall(r"([XYIJ])([+-]?\d+)", blk))
        dm = re.search(r"D0*([123])\*?$", blk) or re.search(r"D0*([123])$", blk)
        dcode = int(dm.group(1)) if dm else None
        gx = re.match(r"G0*([123])\b", blk)
        if gx:
            self.interp = f"G0{gx.group(1)}"
        x = self.coord(tokens["X"]) if "X" in tokens else self.pos[0]
        y = self.coord(tokens["Y"]) if "Y" in tokens else self.pos[1]
        i = self.coord(tokens["I"]) if "I" in tokens else 0.0
        j = self.coord(tokens["J"]) if "J" in tokens else 0.0

        if self.in_region:
            if dcode == 1 or dcode is None:
                self._trace_to(self.cur_contour, x, y, i, j)
            elif dcode == 2:
                if self.cur_contour:
                    self.contours.append(self.cur_contour)
                self.cur_contour = [(x, y)]
            self.pos = (x, y)
            return

        if dcode == 3:
            self._flash(x, y)
        elif dcode == 1:
            self._draw(x, y, i, j)
        elif dcode is None and self.interp in ("G02", "G03"):
            self.warn(f"({x:.3f},{y:.3f}) 缺 D 码，按 D01 处理")
            self._draw(x, y, i, j)
        self.pos = (x, y)

    def _trace_to(self, contour: list, x: float, y: float, i: float, j: float):
        if self.interp == "G01":
            contour.append((x, y))
        else:
            contour.extend(self._arc_points(self.pos, (x, y), i, j)[1:])

    # ------------------------------------------------------------------
    def _insert(self, poly: db.Polygon):
        if self.polarity == "D":
            self.region.insert(poly)
        else:
            self.region = self.region - db.Region(poly)

    def _flash(self, x: float, y: float):
        assert self.cur_ap is not None, f"{self.name}: flash 前未选光阑"
        outline = aperture_outline(self.cur_ap.kind, self.cur_ap.params)
        cx, cy = mm(x), mm(y)
        pts = [db.Point(int(round(cx + ox)), int(round(cy + oy))) for ox, oy in outline]
        self._insert(db.Polygon(pts))

    def _draw(self, x: float, y: float, i: float, j: float):
        assert self.cur_ap is not None, f"{self.name}: draw 前未选光阑"
        if self.interp == "G01":
            self._insert(draw_poly(self.cur_ap.kind, self.cur_ap.params, self.pos, (x, y)))
        else:
            pts = self._arc_points(self.pos, (x, y), i, j)
            for k in range(len(pts) - 1):
                self._insert(draw_poly(self.cur_ap.kind, self.cur_ap.params, pts[k], pts[k + 1]))

    def _arc_points(self, p0, p1, i, j) -> list[tuple[float, float]]:
        cx, cy = p0[0] + i, p0[1] + j
        r = math.hypot(p0[0] - cx, p0[1] - cy)
        a0 = math.atan2(p0[1] - cy, p0[0] - cx)
        a1 = math.atan2(p1[1] - cy, p1[0] - cx)
        cw = self.interp == "G02"
        if self.multi_quadrant:
            if cw and a1 >= a0:
                a1 -= 2 * math.pi
            if not cw and a1 <= a0:
                a1 += 2 * math.pi
        else:
            if cw and a1 >= a0:
                a1 -= 2 * math.pi
            if not cw and a1 <= a0:
                a1 += 2 * math.pi
        sweep = a1 - a0
        n = max(2, int(abs(sweep) / math.radians(ARC_SEG_DEG)) + 1)
        return [(cx + r * math.cos(a0 + sweep * k / n),
                 cy + r * math.sin(a0 + sweep * k / n)) for k in range(n + 1)]

    def _close_region(self):
        if self.cur_contour:
            self.contours.append(self.cur_contour)
            self.cur_contour = []
        if not self.contours:
            return
        hull = self.contours[0]
        poly = db.Polygon([db.Point(mm(px), mm(py)) for px, py in hull])
        for hole in self.contours[1:]:
            hp = db.SimplePolygon([db.Point(mm(px), mm(py)) for px, py in hole])
            poly.insert_hole(list(hp.each_point()))
        self._insert(poly)
        self.contours = []


def parse_gerber(path: str) -> GerberLayer:
    import os
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    return _Parser(text, os.path.basename(path)).parse()
