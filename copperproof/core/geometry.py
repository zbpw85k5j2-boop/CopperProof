"""KLayout 几何基础件：图形生成、凸包、区域距离与波前扩展。"""

from __future__ import annotations

import math
from dataclasses import dataclass

import klayout.db as db

from .. import mm

CIRCLE_VERTS = 64


def circle_poly(x_mm: float, y_mm: float, d_mm: float, n: int = CIRCLE_VERTS) -> db.Polygon:
    r = mm(d_mm) / 2.0
    cx, cy = mm(x_mm), mm(y_mm)
    pts = [
        db.Point(int(round(cx + r * math.cos(2 * math.pi * i / n))),
                 int(round(cy + r * math.sin(2 * math.pi * i / n))))
        for i in range(n)
    ]
    return db.Polygon(pts)


def rect_poly(x_mm: float, y_mm: float, w_mm: float, h_mm: float,
              rot_deg: float = 0.0) -> db.Polygon:
    """以 (x,y) 为中心的矩形，可旋转。"""
    hw, hh = mm(w_mm) / 2.0, mm(h_mm) / 2.0
    corners = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    a = math.radians(rot_deg)
    ca, sa = math.cos(a), math.sin(a)
    cx, cy = mm(x_mm), mm(y_mm)
    pts = [db.Point(int(round(cx + px * ca - py * sa)),
                    int(round(cy + px * sa + py * ca))) for px, py in corners]
    return db.Polygon(pts)


def obround_outline(x_mm: float, y_mm: float, w_mm: float, h_mm: float,
                    n: int = 32) -> list[tuple[float, float]]:
    """长圆孔外轮廓采样点（整数 dbu 坐标）。w>=h，长轴沿 x。"""
    cx, cy = mm(x_mm), mm(y_mm)
    w, h = mm(w_mm), mm(h_mm)
    if w < h:
        w, h = h, w
    r = h / 2.0
    straight = (w - h) / 2.0
    pts: list[tuple[float, float]] = []
    for i in range(n // 2 + 1):
        a = -math.pi / 2 + math.pi * i / (n // 2)
        pts.append((cx + straight + r * math.cos(a), cy + r * math.sin(a)))
    for i in range(n // 2 + 1):
        a = math.pi / 2 + math.pi * i / (n // 2)
        pts.append((cx - straight + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def convex_hull(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[tuple[float, float]] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def aperture_outline(kind: str, params: list[float], n: int = 32) -> list[tuple[float, float]]:
    """凸光阑（C/R/O）以原点为中心的轮廓采样点，单位 dbu。"""
    if kind == "C":
        d = mm(params[0])
        return [(d / 2 * math.cos(2 * math.pi * i / n),
                 d / 2 * math.sin(2 * math.pi * i / n)) for i in range(n)]
    if kind == "R":
        w, h = mm(params[0]), mm(params[1])
        return [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    if kind == "O":
        w, h = mm(params[0]), mm(params[1])
        return obround_outline(0.0, 0.0, params[0], params[1], n=n)
    raise ValueError(f"不支持的光阑类型: {kind}")


def draw_poly(kind: str, params: list[float],
              p1: tuple[float, float], p2: tuple[float, float]) -> db.Polygon:
    """凸光阑沿线段扫掠 = 两端轮廓点的凸包（C/R/O 均为凸形，结果精确）。"""
    outline = aperture_outline(kind, params)
    x1, y1 = mm(p1[0]), mm(p1[1])
    x2, y2 = mm(p2[0]), mm(p2[1])
    pts = [(ox + x1, oy + y1) for ox, oy in outline] + \
          [(ox + x2, oy + y2) for ox, oy in outline]
    hull = convex_hull(pts)
    return db.Polygon([db.Point(int(round(px)), int(round(py))) for px, py in hull])


def rotate_pt(x_mm: float, y_mm: float, rot_deg: float) -> tuple[float, float]:
    a = math.radians(rot_deg)
    ca, sa = math.cos(a), math.sin(a)
    return (x_mm * ca - y_mm * sa, x_mm * sa + y_mm * ca)


def region_distance(a: db.Region, b: db.Region, hi_dbu: int | None = None) -> int:
    """两区域最小间距（dbu）。sized 膨胀二分，已接触返回 0。"""
    if a.is_empty() or b.is_empty():
        return hi_dbu if hi_dbu is not None else 0
    if not (a & b).is_empty():
        return 0
    if hi_dbu is None:
        bb_a, bb_b = a.bbox(), b.bbox()
        hi_dbu = max(bb_a.width(), bb_a.height(), bb_b.width(), bb_b.height()) * 2 + mm(1)
        dbox = bb_a.enlarged(hi_dbu, hi_dbu)
        if not dbox.overlaps(bb_b):
            return hi_dbu
    lo, hi = 0, hi_dbu
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if a.sized(mid).interacting(b).is_empty():
            lo = mid
        else:
            hi = mid
    return hi


@dataclass
class WavefrontResult:
    distance_dbu: int
    iterations: int
    meet_point_dbu: tuple[int, int] | None


def wavefront_distance(src: db.Region, dst: db.Region, blocked: db.Region,
                       step_dbu: int, max_iter: int = 4000) -> WavefrontResult:
    """表面波前扩展：从 src 出发沿可走表面（绕开 blocked 挖槽）膨胀，首触 dst 的
    膨胀步数×步长 即爬电路径长度近似。返回相遇点用于报告定位。"""
    grown = src.dup() - blocked
    total = 0
    for i in range(max_iter):
        if not (grown & dst).is_empty():
            meet = (grown & dst).bbox().center()
            return WavefrontResult(total, i, (meet.x, meet.y))
        nxt = grown.sized(step_dbu) - blocked
        total += step_dbu
        if nxt.area() == grown.area():
            return WavefrontResult(total, i, None)  # 膨胀受阻，永不可达
        grown = nxt
    return WavefrontResult(total, max_iter, None)


def bbox_mm(poly: db.Polygon | db.Box) -> tuple[float, float, float, float]:
    box = poly.bbox() if isinstance(poly, db.Polygon) else poly
    from .. import dbu_to_mm
    return (dbu_to_mm(box.left), dbu_to_mm(box.bottom),
            dbu_to_mm(box.right), dbu_to_mm(box.top))
