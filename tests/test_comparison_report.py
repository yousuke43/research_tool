"""比較結果の HTML 書き出しのテスト. API は呼ばない."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from services import comparison_report
from services import dt_framework as d

ITEMS = json.dumps({
    "conditions": ["会員である", "来場回数が5回以上である"],
    "actions": [{"name": "最終料金", "type": "value", "valueType": "int"}, {"name": "記念品を渡す", "type": "action"}],
}, ensure_ascii=False)


def fill(values: dict) -> str:
    return json.dumps({"results": [
        {"rule_id": rid, "actions": {"最終料金": fee, "記念品を渡す": gift}} for rid, (fee, gift) in values.items()
    ]}, ensure_ascii=False)


def framework_record() -> dict:
    fw = d.build_framework(d.parse_decision_items(ITEMS), exclusions=[d.ExclusionPattern(("N", "Y"), "テスト用")])
    responses = {
        "m/a": fill({"R1": (4000, "X"), "R2": (4500, "-"), "R4": (5000, "-")}),
        "m/b": fill({"R1": (4000, "X"), "R2": ("0.9P", "-"), "R4": (5000, "-")}),
        "m/fail": "",
    }
    results = []
    for model, text in responses.items():
        report = d.validate_fill_response(fw, text, fw.rule_ids)
        results.append({
            "model_id": model, "model_name": model.upper(), "status": "ok" if report.ok else "error",
            "validated_results": report.values, "raw_results": report.raw_values, "raw_response": text,
            "content": d.to_markdown(fw, report.values) if report.ok else "", "error": "" if report.ok else "API Error",
        })
    return {"generation_method": "common_framework", "framework_status": "ok", "framework": fw.to_dict(),
            "source_name": "01_テスト<仕様>", "requirements": "入場料金は5000円。", "results": results}


def conventional_record() -> dict:
    a = "| 区分 | 記述 | R1 | R2 |\n|---|---|---|---|\n| 条件 | 会員である | Y | N |\n| 動作 | 料金 | 4500 | 5000 |"
    b = "| 区分 | 記述 | R1 | R2 |\n|---|---|---|---|\n| 条件 | 会員である | Y | N |\n| 動作 | 料金 | 4000 | 5000 |"
    return {"generation_method": "conventional", "source_name": "02_従来", "requirements": "x",
            "results": [{"model_id": "m/a", "status": "ok", "content": a}, {"model_id": "m/b", "status": "ok", "content": b}]}


class TestComparisonReport(unittest.TestCase):
    def test_framework_report(self):
        text = comparison_report.render_report([(framework_record(), "x")])
        self.assertIn("01_テスト&lt;仕様&gt;", text)  # エスケープされる
        self.assertIn('<tr class="rule diff"><th>R2</th>', text)  # 4500 と 0.9P の不一致
        self.assertIn("⚠", text)  # 型が合わない値
        self.assertIn('<tr class="rule excluded"><th>R3</th>', text)
        self.assertIn("テスト用", text)
        self.assertIn("値を取り出せず比較対象外のモデル: M/FAIL", text)

    def test_conventional_report_and_toc(self):
        text = comparison_report.render_report([(framework_record(), "x"), (conventional_record(), "y")])
        self.assertIn('href="#s2"', text)  # 2件以上なら目次
        self.assertIn("結果が異なる組合せ 1", text)

    def test_write_for_batch_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            batch = Path(tmp) / "batch_20261210_000000_共通DT"
            for name, record in (("01_a", framework_record()), ("02_b", conventional_record())):
                (batch / name).mkdir(parents=True)
                (batch / name / "results.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            written = comparison_report.write_for_folder(batch)
            self.assertEqual(len(written), 3)
            self.assertTrue((batch / "comparison.html").exists())
            self.assertTrue((batch / "01_a" / "comparison.html").exists())


if __name__ == "__main__":
    unittest.main()
