"""端到端验收测试：黄金样例 + 3 个注入错误案例 + 爬电挖槽案例。

每个用例生成完整生产包 → 运行完整核验 → 断言 JSON 报告中的
判定结果与定位坐标。坐标容差 0.3mm。
"""

import json
import os
import shutil
import tempfile
import unittest

from copperproof.cli import run_check
from copperproof.fixtures.golden import make_demo


class CopperProofE2E(unittest.TestCase):
    root: str
    reports: dict[str, dict]

    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix="copperproof-test-")
        make_demo(cls.root)
        cls.reports = {}
        for case in ("golden", "case1_open", "case2_short",
                     "case3_rotation", "case4_creepage"):
            fab = os.path.join(cls.root, case)
            out = os.path.join(fab, "report")
            cls.reports[case] = {
                "code": run_check(fab, out),
                "data": json.load(open(os.path.join(
                    out, "copperproof-report.json"), encoding="utf-8")),
            }

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def _issues(self, case, kind):
        return [i for i in self.reports[case]["data"]["issues"]
                if i["kind"] == kind]

    # 黄金样例：网表全等价、旋转正确、爬电达标
    def test_golden_pass(self):
        r = self.reports["golden"]
        self.assertEqual(r["code"], 0, r["data"]["issues"])
        v = r["data"]["verdict"]
        self.assertTrue(v["pass"])
        self.assertTrue(v["netlist_equivalent"])
        self.assertTrue(v["rotation_ok"])
        self.assertTrue(v["creepage_ok"])
        self.assertGreaterEqual(r["data"]["stats"]["pins_checked"], 20)

    # 注入 1：VCC 开路（走线距 R1.1 焊盘 0.15mm 处断裂）
    def test_case1_open_detected(self):
        r = self.reports["case1_open"]
        self.assertEqual(r["code"], 1)
        self.assertFalse(r["data"]["verdict"]["netlist_equivalent"])
        opens = [i for i in self._issues("case1_open", "OPEN")
                 if i["nets"] == ["VCC"]]
        self.assertTrue(opens, "应检出 VCC 开路")
        iss = opens[0]
        self.assertIn("R1.1", iss["pins"])
        self.assertAlmostEqual(iss["x"], 17.775, delta=0.3)
        self.assertAlmostEqual(iss["y"], 22.5, delta=0.3)
        self.assertAlmostEqual(iss["gap_mm"], 0.15, delta=0.05)

    # 注入 2：U1 第 6/7 脚连锡 → DISCH/TRIG 短路
    def test_case2_short_detected(self):
        r = self.reports["case2_short"]
        self.assertEqual(r["code"], 1)
        shorts = [i for i in self._issues("case2_short", "SHORT")
                  if set(i["nets"]) == {"DISCH", "TRIG"}]
        self.assertTrue(shorts, "应检出 DISCH/TRIG 短路")
        iss = shorts[0]
        self.assertAlmostEqual(iss["x"], 21.75, delta=0.3)
        self.assertAlmostEqual(iss["y"], 15.0, delta=0.3)

    # 注入 3：电解电容 C2 贴片旋转 90°（焊盘完全脱铜）
    def test_case3_rotation_detected(self):
        r = self.reports["case3_rotation"]
        self.assertEqual(r["code"], 1)
        self.assertTrue(r["data"]["verdict"]["netlist_equivalent"])
        self.assertFalse(r["data"]["verdict"]["rotation_ok"])
        finds = [f for f in r["data"]["rotation_findings"]
                 if f["ref"] == "C2"]
        self.assertTrue(finds, "应检出 C2 旋转偏置")
        self.assertAlmostEqual(finds[0]["reported"], 90.0, delta=0.1)
        self.assertAlmostEqual(finds[0]["best"], 0.0, delta=0.1)
        self.assertAlmostEqual(abs(finds[0]["offset"]), 90.0, delta=0.1)

    # 注入 4：删除高压隔离挖槽 → 爬电距离不足
    def test_case4_creepage_violation(self):
        r = self.reports["case4_creepage"]
        self.assertEqual(r["code"], 1)
        self.assertFalse(r["data"]["verdict"]["creepage_ok"])
        cree = r["data"]["creepage"]
        self.assertTrue(cree)
        self.assertAlmostEqual(cree[0]["creepage_mm"], 2.0, delta=0.2)
        self.assertFalse(cree[0]["passed"])

    # 黄金样例中挖槽使爬电路径绕行，爬电 ≫ 直线间隙
    def test_golden_slot_extends_creepage(self):
        cree = self.reports["golden"]["data"]["creepage"]
        self.assertTrue(cree)
        self.assertAlmostEqual(cree[0]["clearance_mm"], 2.0, delta=0.2)
        self.assertGreater(cree[0]["creepage_mm"], 3.0)
        self.assertTrue(cree[0]["passed"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
