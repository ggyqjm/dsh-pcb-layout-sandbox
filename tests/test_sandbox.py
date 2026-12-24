# -*- coding: utf-8 -*-
"""回归测试：python -m unittest discover -s tests -v（无需安装包，纯标准库）"""
import io
import json
import math
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from pcb_sandbox.geometry import proper_intersection, rect_gap  # noqa: E402
from pcb_sandbox.cli import main  # noqa: E402
from pcb_sandbox.model import extract_from_dump  # noqa: E402


def rpt(x, y, d):
    a = math.radians(d)
    c, s = math.cos(a), math.sin(a)
    return x * c - y * s, x * s + y * c


def make_dump():
    """5 器件合成 dump：U1 四脚、R2/R3 两只电阻、C5（VCC5-GND）、DS1；
    R2/R3/C5 都离 U1 很远，C5 违反 decap<=100；R2 的 P00 拉很长。"""
    comps = []

    def add(des, x, y, rot, pads, pid=None):
        pl = []
        for (num, net, dx, dy, w, h) in pads:
            ax, ay = rpt(dx, dy, rot)
            pl.append({"padNumber": num, "netName": net, "x": x + ax, "y": y + ay, "width": w, "height": h})
        c = {"designator": des, "x": x, "y": y, "rotation": rot, "pads": pl}
        if pid:
            c["primitiveId"] = pid
        comps.append(c)

    add("U1", 250, 500, 0, [("1", "VCC5", -150, 0, 30, 30), ("2", "P00", -50, 0, 30, 30),
                            ("3", "P01", 50, 0, 30, 30), ("4", "GND", 150, 0, 30, 30)], "pidU1")
    add("R2", 800, 500, 0, [("1", "P00", -30, 0, 40, 20), ("2", "SEG_A", 30, 0, 40, 20)], "pidR2")
    add("R3", 800, 600, 0, [("1", "P01", -30, 0, 40, 20), ("2", "SEG_B", 30, 0, 40, 20)], "pidR3")
    add("C5", 800, 800, 0, [("1", "VCC5", -15, 0, 30, 20), ("2", "GND", 15, 0, 30, 20)], "pidC5")
    add("DS1", 900, 550, 0, [("1", "SEG_A", 0, -50, 40, 40), ("2", "SEG_B", 0, 50, 40, 40)], "pidDS1")
    return {"board": {"outline": {"minX": 0, "minY": 0, "maxX": 1200, "maxY": 1000}}, "components": comps}


CONS = {
    "fixed": ["DS1"], "board_margin": 10, "body_gap": 5, "exclude_nets": ["GND", "VCC5"],
    "rules": [{"type": "max_pad_dist", "a": "C5.1", "b": "U1.1", "max": 100, "label": "decap"}],
}


class SandboxTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def p(self, name):
        return os.path.join(self.d, name)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = main(list(argv))
        return rc, out.getvalue(), err.getvalue()

    def write(self, name, obj):
        path = self.p(name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        return path

    def test_geometry(self):
        pt = proper_intersection((0, 0), (10, 10), (0, 10), (10, 0))
        self.assertAlmostEqual(pt[0], 5.0)
        self.assertAlmostEqual(pt[1], 5.0)
        # 端点接触不算
        self.assertIsNone(proper_intersection((0, 0), (10, 0), (10, 0), (10, 10)))
        self.assertEqual(rect_gap((0, 0, 10, 10), (20, 0, 30, 10)), 10.0)
        self.assertLess(rect_gap((0, 0, 10, 10), (5, 5, 15, 15)), 0)

    def test_extract_roundtrip_and_profile(self):
        dump = self.write("dump.json", make_dump())
        rc, out, err = self.run_cli("extract", "--dump", dump, "--out", self.p("comps.json"))
        self.assertEqual(rc, 0, err)
        info = json.loads(out)
        self.assertEqual((info["comps"], info["pads"], info["nets"]), (5, 12, 6))
        self.assertLess(info["roundtrip_max_err"], 1e-6)

        # 自定义 profile：字段换成中文/怪名也能抽
        weird = {
            "parts": [{"位号": "U1", "锚点X": 10, "锚点Y": 20, "角度": 90,
                       "焊盘": [{"编号": "1", "网络": "N1", "绝对X": 10, "绝对Y": 40, "宽": 4, "高": 2}]}],
            "板框": [0, 0, 100, 100],
        }
        profile = {"components": "parts", "des": "位号", "x": "锚点X", "y": "锚点Y", "rot": "角度",
                   "pads": "焊盘", "num": "编号", "net": "网络", "px": "绝对X", "py": "绝对Y",
                   "w": "宽", "h": "高", "outline": "板框"}
        comps, stats = extract_from_dump(weird, profile=profile)
        self.assertEqual(stats["pads"], 1)
        self.assertEqual(comps["outline"]["maxX"], 100.0)
        # rot=90 时局部偏移 = R(-90)·(0,20) = (20,0)
        self.assertAlmostEqual(comps["comps"][0]["pads"][0]["dx"], 20.0, places=3)
        self.assertAlmostEqual(comps["comps"][0]["pads"][0]["dy"], 0.0, places=3)

    def test_eval_baseline_and_legality(self):
        self.run_cli("extract", "--dump", self.write("dump.json", make_dump()), "--out", self.p("comps.json"))
        rc, out, err = self.run_cli("eval", "--comps", self.p("comps.json"), "--constraints", self.write("cons.json", CONS),
                                    "--dist", "C5.1:U1.1")
        self.assertEqual(rc, 1)  # 基线违反 decap
        m = json.loads(out)
        self.assertEqual(m["crossings"], 0)
        self.assertEqual(m["constraint_violation_count"], 1)
        self.assertEqual(m["dist"]["C5.1:U1.1"], 747.8)
        self.assertFalse(m["legal"])
        rc, out, _ = self.run_cli("check", "--comps", self.p("comps.json"), "--constraints", self.p("cons.json"))
        self.assertEqual(rc, 1)
        self.assertIn("ILLEGAL", out)

    def test_opt_repair_plan_verify(self):
        self.run_cli("extract", "--dump", self.write("dump.json", make_dump()), "--out", self.p("comps.json"))
        self.write("cons.json", CONS)
        rc, out, err = self.run_cli("opt", "--comps", self.p("comps.json"), "--constraints", self.p("cons.json"),
                                    "--out", self.p("best.json"), "--iters", "3000", "--time-limit", "60", "--seed-rng", "3")
        self.assertEqual(rc, 0, err)
        info = json.loads(out)
        self.assertEqual(info["best"]["constraint_violation_count"], 0)
        self.assertTrue(info["best"]["legal"])
        self.assertLess(info["best"]["ratsnest_mil"], info["start"]["ratsnest_mil"])

        rc, out, _ = self.run_cli("plan", "--comps", self.p("comps.json"), "--place", self.p("best.json"),
                                  "--constraints", self.p("cons.json"), "--out", self.p("plan.json"))
        self.assertEqual(rc, 0)
        plan = json.loads(out)
        self.assertTrue(plan["legal"])
        self.assertTrue(all(ch["pid"] for ch in plan["changes"]))

        # 模拟落位后的 comps_after：按 best.json 改锚点（焊盘局部偏移不变）
        with open(self.p("comps.json"), encoding="utf-8") as f:
            before = json.load(f)
        with open(self.p("best.json"), encoding="utf-8") as f:
            best = json.load(f)
        after = json.loads(json.dumps(before))
        for c in after["comps"]:
            x, y, r = best[c["des"]]
            c["x"], c["y"], c["rot"] = x, y, r
        self.write("after.json", after)
        rc, out, _ = self.run_cli("verify", "--before", self.p("comps.json"), "--after", self.p("after.json"),
                                  "--place", self.p("best.json"))
        self.assertEqual(rc, 0, out)
        self.assertTrue(json.loads(out)["ok"])
        # 故意挪 3 mil -> 必须被抓到
        after["comps"][0]["x"] += 3
        self.write("after_bad.json", after)
        rc, out, _ = self.run_cli("verify", "--before", self.p("comps.json"), "--after", self.p("after_bad.json"),
                                  "--place", self.p("best.json"))
        self.assertEqual(rc, 1)
        self.assertGreater(json.loads(out)["mismatch_count"], 0)

    def test_compare_render(self):
        self.run_cli("extract", "--dump", self.write("dump.json", make_dump()), "--out", self.p("comps.json"))
        self.write("cons.json", CONS)
        self.write("place.json", {"C5": [115, 470, 0]})
        rc, out, err = self.run_cli("compare", "--comps", self.p("comps.json"), "--place", self.p("place.json"),
                                    "--constraints", self.p("cons.json"), "--png", self.p("compare.png"),
                                    "--json", self.p("cmp.json"), "--left-label", "CURRENT", "--right-label", "CANDIDATE")
        data = json.loads(out)
        self.assertFalse(data["left"]["legal"])
        self.assertTrue(data["right"]["legal"])
        self.assertEqual(data["delta"]["crossings"], 0)
        self.assertEqual(data["delta"]["legal_after"], True)
        if rc == 0:
            self.assertTrue(data["ok"])
            self.assertTrue(os.path.exists(self.p("compare.png")))
            self.assertGreater(os.path.getsize(self.p("compare.png")), 5000)
            with open(self.p("cmp.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["right"]["legal"], True)
        else:
            # 无 matplotlib 环境：指标照常返回，只提示未出图
            self.assertEqual(rc, 1, err)
            self.assertFalse(data["ok"])
            self.assertIn("matplotlib", data.get("note", ""))

    def test_compare_without_png(self):
        self.run_cli("extract", "--dump", self.write("dump.json", make_dump()), "--out", self.p("comps.json"))
        self.write("cons.json", CONS)
        self.write("place.json", {"C5": [115, 470, 0]})
        rc, out, err = self.run_cli("compare", "--comps", self.p("comps.json"), "--place", self.p("place.json"),
                                    "--constraints", self.p("cons.json"))
        self.assertEqual(rc, 0, err)
        data = json.loads(out)
        self.assertTrue(data["ok"])
        self.assertIsNone(data["png"])
        self.assertIn("未传 --png", data.get("note", ""))
        self.assertTrue(data["right"]["legal"])
        self.assertFalse(data["left"]["legal"])

    def test_structured_error(self):
        rc, out, err = self.run_cli("extract", "--dump", self.p("nope.json"), "--out", self.p("x.json"))
        self.assertEqual(rc, 2)
        e = json.loads(err)
        self.assertFalse(e["ok"])
        self.assertEqual(e["error"]["code"], "E_FILE_NOT_FOUND")


if __name__ == "__main__":
    unittest.main()
