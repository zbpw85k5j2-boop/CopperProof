"""黄金样例夹具：演示板 BLINKY-555 的全套生产文件生成器。

自写 RS-274X / Excellon 写出器，保证夹具合法且坐标精确。
同一份版图数据同时生成 Gerber 与原理图网表，天然自洽；
再用 copperproof 引擎自检，构成"工具验证夹具、夹具验证工具"的闭环。
"""

from __future__ import annotations

import csv
import json
import os

# ----------------------------------------------------------------------
# 封装库（0° 基准，mm）
FOOTPRINTS = {
    "CONN_2P": {"pads": {"1": {"xy": [2.54, 0], "size": [1.8, 1.8]},
                         "2": {"xy": [-2.54, 0], "size": [1.8, 1.8]}}},
    "ELEC_CP": {"pads": {"1": {"xy": [1.6, 0], "size": [1.2, 2.0]},
                         "2": {"xy": [-1.6, 0], "size": [1.2, 2.0]}},
                "polarized": True, "pin1": "1"},
    "SOIC_8": {"pads": {
        "1": {"xy": [-1.75, 1.905], "size": [0.6, 1.0]},
        "2": {"xy": [-1.75, 0.635], "size": [0.6, 1.0]},
        "3": {"xy": [-1.75, -0.635], "size": [0.6, 1.0]},
        "4": {"xy": [-1.75, -1.905], "size": [0.6, 1.0]},
        "5": {"xy": [1.75, -1.905], "size": [0.6, 1.0]},
        "6": {"xy": [1.75, -0.635], "size": [0.6, 1.0]},
        "7": {"xy": [1.75, 0.635], "size": [0.6, 1.0]},
        "8": {"xy": [1.75, 1.905], "size": [0.6, 1.0]}},
        "polarized": True, "pin1": "1"},
    "R_0603": {"pads": {"1": {"xy": [0.775, 0], "size": [0.9, 0.9]},
                        "2": {"xy": [-0.775, 0], "size": [0.9, 0.9]}}},
    "C_0603": {"pads": {"1": {"xy": [0.775, 0], "size": [0.9, 0.9]},
                        "2": {"xy": [-0.775, 0], "size": [0.9, 0.9]}}},
    "LED_0603": {"pads": {"A": {"xy": [0.775, 0], "size": [0.9, 0.9]},
                          "K": {"xy": [-0.775, 0], "size": [0.9, 0.9]}},
                 "polarized": True, "pin1": "A"},
    "TP_1P": {"pads": {"1": {"xy": [0, 0], "size": [1.2, 1.2]}}},
}

# 位号, 封装, x, y, 旋转, 层, 物料值
PLACEMENTS = [
    ("J1", "CONN_2P", 5.0, 15.0, 0, "T", "DC-005"),
    ("C2", "ELEC_CP", 10.0, 24.0, 0, "T", "100uF/25V"),
    ("U1", "SOIC_8", 20.0, 15.0, 0, "T", "NE555DR"),
    ("R1", "R_0603", 17.0, 22.0, 0, "T", "1k"),
    ("R2", "R_0603", 25.0, 22.0, 0, "T", "10k"),
    ("R3", "R_0603", 27.0, 8.0, 0, "T", "330R"),
    ("C1", "C_0603", 26.0, 24.0, 90, "T", "10nF"),
    ("D1", "LED_0603", 33.0, 8.0, 0, "T", "LED-RED"),
    ("TP1", "TP_1P", 38.0, 27.0, 0, "T", "HV_L"),
    ("TP2", "TP_1P", 38.0, 23.8, 0, "T", "HV_N"),
]

NETLIST = {
    "design": "BLINKY-555",
    "nets": {
        "VCC": ["J1.1", "C2.1", "R1.1", "U1.4", "U1.8"],
        "GND": ["J1.2", "C2.2", "U1.1", "C1.2", "D1.K"],
        "DISCH": ["U1.7", "R2.2"],
        "TRIG": ["U1.6", "R1.2", "R2.1", "C1.1"],
        "OUT": ["U1.3", "R3.1"],
        "LED": ["R3.2", "D1.A"],
        "HV_L": ["TP1.1"],
        "HV_N": ["TP2.1"],
    },
    "creepage_rules": [
        {"a": "HV_L", "b": "HV_N",
         "min_clearance_mm": 1.5, "min_creepage_mm": 3.0}
    ],
}

# 走线：(网络, 层, x1, y1, x2, y2, 线宽)
TRACES = [
    ("VCC", "top", 7.54, 15, 14.5, 15, 0.3),
    ("VCC", "top", 11.6, 15, 11.6, 24, 0.3),
    ("VCC", "top", 11.6, 24, 17.775, 24, 0.3),
    ("VCC", "top", 17.775, 24, 17.775, 22, 0.3),
    ("VCC", "top", 14.5, 15, 14.5, 13.095, 0.3),
    ("VCC", "top", 14.5, 13.095, 19.5, 13.095, 0.3),
    ("VCC", "top", 19.5, 13.095, 19.5, 0.8, 0.3),
    ("VCC", "top", 19.5, 0.8, 35.0, 0.8, 0.3),
    ("VCC", "top", 35.0, 0.8, 35.0, 17.3, 0.3),
    ("VCC", "top", 35.0, 17.3, 21.9, 17.3, 0.3),
    ("GND", "top", 2.46, 15, 4.0, 18.0, 0.3),
    ("GND", "top", 4.0, 18.0, 4.0, 24.5, 0.3),
    ("GND", "top", 4.0, 24.5, 8.4, 24.5, 0.3),
    ("GND", "top", 18.25, 16.905, 17.5, 17.2, 0.3),
    ("GND", "top", 26.0, 22.9, 24.5, 22.9, 0.3),
    ("GND", "top", 24.5, 22.9, 24.5, 25.5, 0.3),
    ("GND", "top", 32.225, 8.0, 32.225, 5.0, 0.3),
    ("GND", "top", 32.225, 5.0, 34.0, 5.0, 0.3),
    ("DISCH", "top", 21.75, 15.635, 20.6, 15.635, 0.3),
    ("DISCH", "top", 20.6, 15.635, 20.6, 16.5, 0.3),
    ("DISCH", "bottom", 20.6, 16.5, 24.225, 20.3, 0.3),
    ("DISCH", "top", 24.225, 20.3, 24.225, 21.9, 0.3),
    ("TRIG", "top", 21.75, 14.365, 18.9, 14.365, 0.3),
    ("TRIG", "top", 18.9, 14.365, 18.9, 19.6, 0.3),
    ("TRIG", "top", 18.9, 19.6, 27.5, 19.6, 0.3),
    ("TRIG", "top", 25.775, 19.6, 25.775, 21.9, 0.3),
    ("TRIG", "top", 16.225, 22.0, 16.225, 19.6, 0.3),
    ("TRIG", "top", 16.225, 19.6, 18.9, 19.6, 0.3),
    ("TRIG", "top", 27.5, 19.6, 27.5, 25.8, 0.3),
    ("TRIG", "top", 27.5, 25.8, 26.0, 25.8, 0.3),
    ("TRIG", "top", 26.0, 25.8, 26.0, 25.0, 0.3),
    ("OUT", "top", 18.25, 14.365, 19.3, 13.73, 0.3),
    ("OUT", "top", 19.3, 13.73, 20.5, 13.73, 0.3),
    ("OUT", "top", 20.5, 13.73, 20.5, 2.4, 0.3),
    ("OUT", "top", 20.5, 2.4, 24.4, 2.4, 0.3),
    ("OUT", "top", 24.4, 2.4, 24.4, 1.2, 0.3),
    ("OUT", "top", 24.4, 1.2, 28.0, 1.2, 0.3),
    ("OUT", "top", 28.0, 1.2, 28.0, 7.8, 0.3),
    ("LED", "top", 26.225, 8.0, 26.225, 10.5, 0.3),
    ("LED", "top", 26.225, 10.5, 33.775, 10.5, 0.3),
    ("LED", "top", 33.775, 10.5, 33.775, 8.2, 0.3),
    ("GND", "bottom", 4.0, 18.0, 17.5, 17.2, 0.3),
    ("GND", "bottom", 17.5, 17.2, 24.5, 25.5, 0.3),
    ("GND", "bottom", 24.5, 25.5, 34.0, 5.0, 0.3),
]

VIAS = [(4.0, 18.0), (17.5, 17.2), (24.5, 25.5), (34.0, 5.0),
        (20.6, 16.5), (24.225, 20.3)]
VIA_DRILL = 0.4
VIA_PAD = 0.8

SLOT_RECT = (34.5, 24.55, 41.5, 25.55)  # l, b, r, t — TP1/TP2 间铣槽


# ----------------------------------------------------------------------
def _rot(x: float, y: float, deg: float) -> tuple[float, float]:
    import math
    a = math.radians(deg)
    return (x * math.cos(a) - y * math.sin(a),
            x * math.sin(a) + y * math.cos(a))


def pad_positions() -> list[tuple[str, str, float, float, float, float, str]]:
    """(ref, pin, abs_x, abs_y, w, h, layer) 全表。"""
    out = []
    for ref, fp_name, px, py, rot, layer, _val in PLACEMENTS:
        fp = FOOTPRINTS[fp_name]
        for pin, pd in fp["pads"].items():
            dx, dy = _rot(pd["xy"][0], pd["xy"][1], rot)
            out.append((ref, pin, px + dx, py + dy,
                        pd["size"][0], pd["size"][1], layer))
    return out


class GerberWriter:
    def __init__(self) -> None:
        self.apertures: dict[tuple, int] = {}
        self.body: list[str] = []
        self._next = 10

    def _ap(self, key: tuple) -> int:
        if key not in self.apertures:
            self.apertures[key] = self._next
            self._next += 1
        return self.apertures[key]

    @staticmethod
    def _c(v: float) -> str:
        return str(int(round(v * 1_000_000)))

    def flash_circle(self, x: float, y: float, dia: float):
        d = self._ap(("C", round(dia, 6)))
        self.body.append(f"D{d}*")
        self.body.append(f"X{self._c(x)}Y{self._c(y)}D03*")

    def flash_rect(self, x: float, y: float, w: float, h: float):
        d = self._ap(("R", round(w, 6), round(h, 6)))
        self.body.append(f"D{d}*")
        self.body.append(f"X{self._c(x)}Y{self._c(y)}D03*")

    def draw(self, x1: float, y1: float, x2: float, y2: float, w: float):
        d = self._ap(("C", round(w, 6)))
        self.body.append(f"D{d}*")
        self.body.append(f"X{self._c(x1)}Y{self._c(y1)}D02*")
        self.body.append(f"X{self._c(x2)}Y{self._c(y2)}D01*")

    def region(self, pts: list[tuple[float, float]]):
        self.body.append("G36*")
        self.body.append(f"X{self._c(pts[0][0])}Y{self._c(pts[0][1])}D02*")
        for p in pts[1:]:
            self.body.append(f"X{self._c(p[0])}Y{self._c(p[1])}D01*")
        self.body.append("G37*")

    def emit(self) -> str:
        lines = ["G04 copperproof golden fixture *",
                 "%FSLAX46Y46*%", "%MOMM*%", "%LPD*%"]
        for key, code in sorted(self.apertures.items(), key=lambda kv: kv[1]):
            if key[0] == "C":
                lines.append(f"%ADD{code}C,{key[1]:.6f}*%")
            else:
                lines.append(f"%ADD{code}R,{key[1]:.6f}X{key[2]:.6f}*%")
        lines.extend(self.body)
        lines.append("M02*")
        return "\n".join(lines) + "\n"


def write_drill(path: str, holes: list[tuple[float, float, float]]):
    tools: dict[float, int] = {}
    for _, _, dia in holes:
        tools.setdefault(dia, len(tools) + 1)
    lines = ["M48", "METRIC"]
    for dia, t in sorted(tools.items(), key=lambda kv: kv[1]):
        lines.append(f"T{t}C{dia:.3f}")
    lines.append("%")
    lines.append("G90")
    lines.append("G05")
    cur = None
    for x, y, dia in holes:
        t = tools[dia]
        if t != cur:
            lines.append(f"T{t}")
            cur = t
        lines.append(f"X{x:.3f}Y{y:.3f}")
    lines.append("M30")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def build_bundle(out_dir: str, *, mutation: str | None = None):
    """生成一套完整生产包。mutation: None | 'open' | 'short' | 'rotation' | 'noslot'"""
    g = os.path.join(out_dir, "gerber")
    d = os.path.join(out_dir, "drill")
    a = os.path.join(out_dir, "asm")
    dsn = os.path.join(out_dir, "design")
    for p in (g, d, a, dsn):
        os.makedirs(p, exist_ok=True)

    pads = pad_positions()
    traces = list(TRACES)

    if mutation == "open":
        # 开路注入：VCC 至 R1.1 的走线在焊盘前 0.15mm 处断裂
        traces = [t if not (t[0] == "VCC" and t[1] == "top"
                            and t[2] == 17.775 and t[3] == 24.0)
                  else ("VCC", "top", 17.775, 24, 17.775, 22.75, 0.3)
                  for t in traces]
    elif mutation == "short":
        # 短路注入：U1 第 6/7 脚间连锡（0.4mm 锡桥）
        traces.append(("DISCH", "top", 21.75, 14.7, 21.75, 15.3, 0.4))

    # 铜层 Gerber
    for layer, fname in (("top", "BLINKY-F_Cu.gtl"),
                         ("bottom", "BLINKY-B_Cu.gbl")):
        w = GerberWriter()
        for _ref, _pin, x, y, pw, ph, play in pads:
            if play == "T" and layer == "top" and not (
                    _ref.startswith("TP") or _ref in ("J1",)):
                w.flash_rect(x, y, pw, ph)
        for _ref, _pin, x, y, pw, ph, play in pads:
            if play == "T" and layer == "top" and _ref.startswith("TP"):
                w.flash_circle(x, y, pw)
        if layer == "top":  # J1 通孔连接器焊盘
            for _ref, _pin, x, y, pw, ph, play in pads:
                if _ref == "J1":
                    w.flash_circle(x, y, 1.8)
        for vx, vy in VIAS:
            w.flash_circle(vx, vy, VIA_PAD)
        for _net, tlayer, x1, y1, x2, y2, tw in traces:
            if tlayer == layer:
                w.draw(x1, y1, x2, y2, tw)
        with open(os.path.join(g, fname), "w", encoding="utf-8") as f:
            f.write(w.emit())

    # 挖槽层（铣槽：TP1/TP2 之间）
    slot_path = None
    if mutation != "noslot":
        w = GerberWriter()
        l, b, r, t = SLOT_RECT
        w.region([(l, b), (r, b), (r, t), (l, t)])
        slot_path = os.path.join(g, "BLINKY-Slot.gm1")
        with open(slot_path, "w", encoding="utf-8") as f:
            f.write(w.emit())

    # 钻孔：过孔 + J1 通孔焊盘
    holes = [(vx, vy, VIA_DRILL) for vx, vy in VIAS]
    holes += [(7.54, 15.0, 1.0), (2.46, 15.0, 1.0)]
    write_drill(os.path.join(d, "BLINKY-PTH.drl"), holes)

    # 坐标文件（rotation 注入：C2 转错 90°）
    pnp_path = os.path.join(a, "BLINKY-PNP.csv")
    with open(pnp_path, "w", encoding="utf-8", newline="") as f:
        wcsv = csv.writer(f)
        wcsv.writerow(["Designator", "Mid X", "Mid Y", "Rotation",
                       "Layer", "Footprint", "Value"])
        for ref, fp_name, px, py, rot, layer, val in PLACEMENTS:
            if mutation == "rotation" and ref == "C2":
                rot = 90  # 注入：贴片机来料角度错误
            wcsv.writerow([ref, f"{px:.3f}", f"{py:.3f}", rot, layer,
                           fp_name, val])

    with open(os.path.join(a, "BLINKY-BOM.csv"), "w", encoding="utf-8",
              newline="") as f:
        wcsv = csv.writer(f)
        wcsv.writerow(["Designator", "Value", "Footprint", "LCSC"])
        for ref, fp_name, _px, _py, _rot, _layer, val in PLACEMENTS:
            wcsv.writerow([ref, val, fp_name, "C" + str(10000 + len(ref))])

    with open(os.path.join(dsn, "netlist.json"), "w", encoding="utf-8") as f:
        json.dump(NETLIST, f, ensure_ascii=False, indent=2)
    with open(os.path.join(dsn, "footprints.json"), "w", encoding="utf-8") as f:
        json.dump(FOOTPRINTS, f, ensure_ascii=False, indent=2)

    manifest = {
        "design": "BLINKY-555",
        "copper": {"top": "gerber/BLINKY-F_Cu.gtl",
                   "bottom": "gerber/BLINKY-B_Cu.gbl"},
        "drills": ["drill/BLINKY-PTH.drl"],
        "pnp": "asm/BLINKY-PNP.csv",
        "bom": "asm/BLINKY-BOM.csv",
        "netlist": "design/netlist.json",
        "footprints": "design/footprints.json",
    }
    if slot_path:
        manifest["slots"] = "gerber/BLINKY-Slot.gm1"
    with open(os.path.join(out_dir, "copperproof.json"), "w",
              encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)


def make_demo(out_root: str):
    cases = {
        "golden": None,
        "case1_open": "open",
        "case2_short": "short",
        "case3_rotation": "rotation",
        "case4_creepage": "noslot",
    }
    for name, mut in cases.items():
        build_bundle(os.path.join(out_root, name), mutation=mut)
