"""原理侧网表加载：.eprj3（嘉立创EDA专业版工程容器）适配器 + JSON 互通格式。

.eprj3 为 zip 容器：扫描其中 JSON 文档，启发式识别含网络表的条目
（键含 "nets"/"NETS" 且值为 网络名->引脚列表 的映射）。识别失败时给出
明确报错并建议导出 JSON 互通格式，绝不静默猜错。

JSON 互通格式（本工具定义，亦为本项目夹具的黄金真值）：
{
  "design": "BLINKY-555",
  "nets": { "VCC": ["J1.1", "U1.8"], "GND": ["J1.2", "U1.1"] },
  "creepage_rules": [ {"a": "NET_L", "b": "NET_N",
                       "min_clearance_mm": 1.5, "min_creepage_mm": 3.0} ]
}
引脚编码统一 "REFDES.PIN"。min_mm 为兼容字段，未区分时同时作为两类阈值。
"""

from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass, field


@dataclass
class CreepageRule:
    a: str
    b: str
    min_clearance_mm: float
    min_creepage_mm: float


@dataclass
class Schematic:
    design: str
    nets: dict[str, list[str]]                       # net -> ["U1.3", ...]
    creepage_rules: list[CreepageRule] = field(default_factory=list)

    def pin_net(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for net, pins in self.nets.items():
            for p in pins:
                out[p] = net
        return out

    def components(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for pins in self.nets.values():
            for p in pins:
                ref, _, pin = p.partition(".")
                out.setdefault(ref, []).append(pin)
        return out


def _from_obj(obj: dict, source: str) -> Schematic:
    nets_raw = None
    for key in ("nets", "NETS", "Nets"):
        if isinstance(obj.get(key), dict):
            nets_raw = obj[key]
            break
    if nets_raw is None:
        raise ValueError(f"{source}: 未找到 nets 映射")
    nets: dict[str, list[str]] = {}
    for name, pins in nets_raw.items():
        if isinstance(pins, dict):
            pins = [f"{r}.{p}" for r, pp in pins.items()
                    for p in (pp if isinstance(pp, list) else [pp])]
        nets[str(name)] = [str(p) for p in pins]
    rules = []
    for r in obj.get("creepage_rules", []):
        fallback = float(r.get("min_mm", 0.0))
        rules.append(CreepageRule(
            str(r["a"]), str(r["b"]),
            float(r.get("min_clearance_mm", fallback)),
            float(r.get("min_creepage_mm", fallback))))
    return Schematic(str(obj.get("design", "unknown")), nets, rules)


def load_schematic(path: str) -> Schematic:
    if path.lower().endswith((".eprj3", ".epro", ".zip")):
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                if not name.lower().endswith(".json"):
                    continue
                try:
                    obj = json.loads(zf.read(name).decode("utf-8", errors="replace"))
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict) and any(k in obj for k in ("nets", "NETS", "Nets")):
                    return _from_obj(obj, f"{path}:{name}")
        raise ValueError(
            f"{path}: 未在工程容器中找到网络表 JSON；请确认原理图已保存，"
            "或改用 copperproof 的 JSON 互通网表格式"
        )
    with open(path, "r", encoding="utf-8") as f:
        return _from_obj(json.load(f), path)
