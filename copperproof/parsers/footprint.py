"""封装库：定义 0° 基准下各焊盘相对器件中心的位置、尺寸与极性标记。

库为普通 JSON：
{
  "R_0603": {
    "pads": {"1": {"xy": [0.775, 0], "size": [0.9, 0.9]},
             "2": {"xy": [-0.775, 0], "size": [0.9, 0.9]}},
    "polarized": false
  },
  "LED_0603": {
    "pads": {"A": {"xy": [0.775, 0], "size": [0.9, 0.9]},
             "K": {"xy": [-0.775, 0], "size": [0.9, 0.9]}},
    "polarized": true, "pin1": "A"
  }
}
极性器件的 pin1 即"一脚基准"方向（0° 时指向 +X）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass


@dataclass
class PadDef:
    name: str
    x: float   # mm, 相对器件中心, 0°
    y: float
    w: float
    h: float


@dataclass
class Footprint:
    name: str
    pads: list[PadDef]
    polarized: bool = False
    pin1: str = ""

    def pad(self, name: str) -> PadDef | None:
        for p in self.pads:
            if p.name == name:
                return p
        return None


class FootprintLib:
    def __init__(self, fps: dict[str, Footprint]):
        self.footprints = fps

    def get(self, name: str) -> Footprint | None:
        return self.footprints.get(name)

    @classmethod
    def load(cls, path: str) -> "FootprintLib":
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        fps: dict[str, Footprint] = {}
        for name, spec in raw.items():
            pads = [
                PadDef(str(pn), float(pd["xy"][0]), float(pd["xy"][1]),
                       float(pd.get("size", [0.5, 0.5])[0]),
                       float(pd.get("size", [0.5, 0.5])[1]))
                for pn, pd in spec["pads"].items()
            ]
            fps[name] = Footprint(name, pads, bool(spec.get("polarized", False)),
                                  str(spec.get("pin1", "")))
        return cls(fps)
