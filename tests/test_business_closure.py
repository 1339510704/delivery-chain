#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""业务执行闭环测试：变更单生成、审批执行、回滚、幂等、缺参拦截。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import business_closure as BC  # noqa: E402


class TestSapDoc(unittest.TestCase):
    def test_reschedule_doc_has_bapi_and_all_params(self):
        doc = BC.build_sap_doc(
            "production_order_reschedule",
            {
                "order_no": "400000227273",
                "start_date": "2026-12-23",
                "finish_date": "2026-12-30",
                "release_date": "2026-12-22",
            },
        )
        self.assertEqual(doc["bapi"], "BAPI_PRODORD_CHANGE")
        self.assertEqual(doc["sap_object"], "PRODUCTIONORDER")
        self.assertEqual(doc["params"]["NUMBER"], "400000227273")
        self.assertTrue(doc["executable"])
        self.assertEqual(doc["missing_params"], [])

    def test_missing_param_blocks_execution(self):
        doc = BC.build_sap_doc("production_order_reschedule", {"order_no": "X"})
        self.assertFalse(doc["executable"])
        self.assertIn("BASIC_FINISH_DATE", doc["missing_params"])

    def test_unknown_action_rejected(self):
        with self.assertRaises(ValueError):
            BC.build_sap_doc("drop_database", {"order_no": "X"})

    def test_doc_never_claims_sap_executed(self):
        doc = BC.build_sap_doc("production_order_reschedule", {"order_no": "X"})
        note = doc["execution_note"]
        self.assertIn("未在 SAP 执行", note)


class TestLifecycle(unittest.TestCase):
    def _new(self, order="TEST-ORDER-1"):
        p = BC.plan(
            "production_order_reschedule",
            order,
            {
                "start_date": "2026-12-23",
                "finish_date": "2026-12-30",
                "release_date": "2026-12-22",
            },
            note="单元测试",
        )
        return p["change_id"]

    def test_plan_then_apply_then_rollback(self):
        cid = self._new("TEST-ORDER-A")
        self.assertEqual(BC.get_change(cid)["status"], "planned")

        r = BC.apply(cid, actor="tester")
        self.assertTrue(r["ok"])
        self.assertEqual(BC.get_change(cid)["status"], "applied")

        r2 = BC.rollback(cid, actor="tester")
        self.assertTrue(r2["ok"])
        self.assertEqual(BC.get_change(cid)["status"], "rolled_back")

    def test_apply_is_idempotent_guarded(self):
        cid = self._new("TEST-ORDER-B")
        BC.apply(cid, actor="tester")
        again = BC.apply(cid, actor="tester")
        self.assertFalse(again["ok"])
        self.assertIn("已执行", again["error"])

    def test_rollback_requires_applied(self):
        cid = self._new("TEST-ORDER-C")
        r = BC.rollback(cid, actor="tester")
        self.assertFalse(r["ok"])
        self.assertIn("只有已执行的才能回滚", r["error"])

    def test_cannot_apply_rolled_back(self):
        cid = self._new("TEST-ORDER-D")
        BC.apply(cid, actor="tester")
        BC.rollback(cid, actor="tester")
        r = BC.apply(cid, actor="tester")
        self.assertFalse(r["ok"])

    def test_log_records_every_step(self):
        cid = self._new("TEST-ORDER-E")
        BC.apply(cid, actor="tester")
        BC.rollback(cid, actor="tester")
        d = BC.get_change(cid)
        actions = [l["action"] for l in d["log"]]
        self.assertEqual(actions, ["plan", "apply", "rollback"])

    def test_unknown_change_returns_none(self):
        self.assertIsNone(BC.get_change("CHG-NOT-EXIST"))


class TestListing(unittest.TestCase):
    def test_list_returns_stats(self):
        BC.plan("production_order_reschedule", "TEST-ORDER-F", {"finish_date": "2026-12-30"})
        out = BC.list_changes(limit=20)
        self.assertIn("changes", out)
        self.assertIn("stats", out)
        for key in ("planned", "applied", "rolled_back"):
            self.assertIn(key, out["stats"])

    def test_filter_by_status(self):
        out = BC.list_changes(limit=20, status="applied")
        for c in out["changes"]:
            self.assertEqual(c["status"], "applied")


if __name__ == "__main__":
    unittest.main(verbosity=2)
