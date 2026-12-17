"""铜证 CopperProof — 制造几何反向提取与生产包全等价核验引擎。"""

__version__ = "0.1.0"

DBU_PER_MM = 10000  # 0.1 µm


def mm(v: float) -> int:
    """毫米 -> KLayout 整数数据库单位。"""
    return int(round(v * DBU_PER_MM))


def dbu_to_mm(v) -> float:
    return v / DBU_PER_MM
