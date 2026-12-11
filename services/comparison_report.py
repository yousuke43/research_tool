"""比較結果を、アプリを起動せずにブラウザで見られる HTML 1ファイルに書き出す. Qt 非依存.

results.json (1仕様分) から、アプリの比較タブと同じ計算で比較表を作る。
CSS・JavaScript はすべて HTML に埋め込むので、ファイル 1 つだけで表示できる (ネット接続も不要)。

    新方式 (共通DT)  1行 = 1ルール。各動作項目について全モデルの値を並べ、判定区分で色分けする
                     (計算は services/framework_comparison.py。比較画面の「共通DT比較」と同じ)
    従来方式          各モデルの Markdown 表を記述で対応付け、条件の組合せごとに値を並べる
                     (計算は services/table_comparison.py。表記ゆれの手動統合は反映されない)

保存先:
    各仕様フォルダ          <仕様フォルダ>/comparison.html (結果を保存するたびに自動)
    一括実行フォルダ        batch_<日時>/comparison.html (その一括実行の全仕様分)
    履歴画面からの書き出し  outputs/exports/comparison_<日時>.html (選択した結果)

既存の結果から作り直す:
    python -m services.comparison_report <仕様フォルダ または batch_ フォルダ> ...
    python -m services.comparison_report --all     (outputs/ 以下のすべて)
"""

from __future__ import annotations

import html
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from models.experiment import METHOD_COMMON_FRAMEWORK
from services.dt_framework import CommonFramework, format_value
from services.framework_comparison import (
    CATEGORY_APPLICABILITY_MISMATCH,
    CATEGORY_EXACT,
    CATEGORY_EXCLUDED,
    CATEGORY_FAILED,
    CATEGORY_LABELS,
    CATEGORY_SEMANTIC,
    CATEGORY_VALUE_MISMATCH,
    comparison_for_record,
)

REPORT_FILE = "comparison.html"

_DIFF_CATEGORIES = (CATEGORY_VALUE_MISMATCH, CATEGORY_APPLICABILITY_MISMATCH)
_CATEGORY_CLASS = {
    CATEGORY_EXACT: "c-exact",
    CATEGORY_SEMANTIC: "c-semantic",
    CATEGORY_VALUE_MISMATCH: "c-value",
    CATEGORY_APPLICABILITY_MISMATCH: "c-applic",
    CATEGORY_FAILED: "c-failed",
    CATEGORY_EXCLUDED: "c-excluded",
}
_META_KEYS = ("番号", "区分", "テーマ", "解釈揺れ", "揺れの内容")


def _e(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def _first_line(text: str) -> str:
    text = (text or "").strip()
    return text.splitlines()[0] if text else ""


def _title_of(record: dict, run_dir: str = "") -> str:
    return record.get("source_name") or Path(run_dir or record.get("output_dir") or "").name or "(手動入力)"


def _model_titles(record: dict) -> dict[str, str]:
    return {
        (r.get("model_id") or str(i)): (r.get("model_name") or r.get("model_id") or str(i))
        for i, r in enumerate(record.get("results") or [])
    }


# ------------------------------------------------------------ 新方式 (共通DT)

def _framework_section(record: dict) -> tuple[str, dict]:
    """(HTML, 集計) を返す. 集計は目次に使う."""
    comparison = comparison_for_record(record)
    try:
        framework = CommonFramework.from_dict(record.get("framework") or {})
    except (KeyError, TypeError, ValueError):
        framework = None
    if not comparison or framework is None or not framework.rules:
        reason = record.get("framework_error") or "比較結果がありません (枠組みが作られていない・生成結果がない)。"
        return f'<p class="note">{_e(reason)}</p>', {}

    titles = _model_titles(record)
    failed = comparison.get("failed_models") or []
    partial = set(comparison.get("partial_models") or [])
    models = [k for k in comparison.get("model_keys") or [] if k not in failed]
    counts = comparison.get("counts") or {}
    rules_by_id = {r["rule_id"]: r for r in comparison.get("rules") or []}
    n_cond = len(framework.conditions)

    parts = [_counts_html(counts)]
    if partial:
        parts.append(
            '<p class="note">形式不正だが、取り出せた値で比較に含めたモデル: '
            + "、".join(_e(titles.get(k, k)) for k in partial) + "</p>"
        )
    if failed:
        parts.append(
            '<p class="note">値を取り出せず比較対象外のモデル: '
            + "、".join(_e(titles.get(k, k)) for k in failed) + "</p>"
        )

    legend = "".join(f"<tr><th>C{i}</th><td>{_e(c)}</td></tr>" for i, c in enumerate(framework.conditions, 1))
    actions = "".join(
        f"<tr><th>{_e(a.name)}</th><td>{_e(a.value_type if a.type == 'value' else 'X / -')}</td></tr>"
        for a in framework.actions
    )
    parts.append(
        '<div class="legend"><table class="mini"><caption>条件</caption>' + legend + "</table>"
        '<table class="mini"><caption>動作 (型)</caption>' + actions + "</table></div>"
    )
    if not models:
        parts.append('<p class="note">比較できるモデルがありません。</p>')
        return "".join(parts), counts

    head1 = '<th rowspan="2">ルール</th>' + "".join(f'<th rowspan="2">C{i}</th>' for i in range(1, n_cond + 1))
    head1 += '<th rowspan="2">判定</th>'
    head1 += "".join(f'<th colspan="{len(models)}" class="grp">{_e(a.name)}</th>' for a in framework.actions)
    head2 = "".join(
        f'<th class="model">{_e(titles.get(k, k))}</th>' for _ in framework.actions for k in models
    )
    body = []
    for rule in framework.rules:
        data = rules_by_id.get(rule.rule_id) or {}
        category = data.get("category", CATEGORY_FAILED)
        diff = " diff" if category in _DIFF_CATEGORIES else ""
        cells = [f"<th>{_e(rule.rule_id)}</th>"] + [f'<td class="yn">{v}</td>' for v in rule.values]
        cells.append(f'<td class="cat {_CATEGORY_CLASS[category]}">{_e(CATEGORY_LABELS[category])}</td>')
        for action in framework.actions:
            info = (data.get("actions") or {}).get(action.name) or {}
            cls = _CATEGORY_CLASS.get(info.get("category", CATEGORY_FAILED), "c-failed")
            values = info.get("values") or {}
            mismatch = set(info.get("type_mismatch") or [])
            for key in models:
                if key not in values:
                    cells.append(f'<td class="{cls} missing">(なし)</td>')
                    continue
                text = _e(format_value(values[key]))
                if key in mismatch:
                    text += f' <span class="warn" title="{_e(action.value_type)} 型と合わない値">⚠</span>'
                cells.append(f'<td class="{cls}">{text}</td>')
        body.append(f'<tr class="rule{diff}">' + "".join(cells) + "</tr>")
    for ex in framework.excluded_rules:
        span = len(framework.actions) * len(models)
        body.append(
            '<tr class="rule excluded">'
            f"<th>{_e(ex.rule_id)}</th>" + "".join(f'<td class="yn">{v}</td>' for v in ex.values)
            + f'<td class="cat c-excluded">{_e(CATEGORY_LABELS[CATEGORY_EXCLUDED])}</td>'
            + f'<td colspan="{span}" class="c-excluded">{_e(framework.exclusion_reason(ex))}</td></tr>'
        )
    parts.append(
        '<div class="scroll"><table class="cmp"><thead><tr>' + head1 + "</tr><tr>" + head2
        + "</tr></thead><tbody>" + "".join(body) + "</tbody></table></div>"
    )
    return "".join(parts), counts


def _counts_html(counts: dict) -> str:
    chips = []
    for category, label in CATEGORY_LABELS.items():
        n = counts.get(category, 0)
        if n or category in _DIFF_CATEGORIES:
            chips.append(f'<span class="chip {_CATEGORY_CLASS[category]}">{_e(label)} {n}</span>')
    return '<p class="chips">' + "".join(chips) + "</p>"


# ------------------------------------------------------------------ 従来方式

def _conventional_section(record: dict) -> tuple[str, dict]:
    from services.decision_table_parser import DecisionTableParseError, parse_decision_table
    from services.table_comparison import align_labels, compare_tables

    titles = _model_titles(record)
    tables, skipped = {}, []
    for i, result in enumerate(record.get("results") or []):
        key = result.get("model_id") or str(i)
        if result.get("status") != "ok":
            skipped.append(f"{titles.get(key, key)} (生成失敗)")
            continue
        try:
            tables[key] = parse_decision_table(result.get("content", ""))
        except DecisionTableParseError as exc:
            skipped.append(f"{titles.get(key, key)} (表を読めない: {exc})")
    parts = []
    if skipped:
        parts.append('<p class="note">比較対象外: ' + "、".join(_e(s) for s in skipped) + "</p>")
    if len(tables) < 2:
        parts.append('<p class="note">比較できるモデルが 2 つ未満です。</p>')
        return "".join(parts), {}

    alignment = align_labels(tables)
    result = compare_tables(tables, alignment)
    conds, acts = result.condition_groups, result.action_groups
    models = list(tables)
    conflicts = sum(1 for g in result.groups if g.has_conflict)
    counts = {CATEGORY_VALUE_MISMATCH: conflicts}
    parts.append(
        f'<p class="chips"><span class="chip c-value">結果が異なる組合せ {conflicts}</span>'
        f'<span class="chip c-exact">組合せ 全 {len(result.groups)}</span></p>'
    )
    incomplete = [g for cat in ("condition", "action") for g in alignment.incomplete_groups(cat)]
    if incomplete:
        parts.append(
            '<p class="note">一部のモデルにしかない項目 (表記ゆれの可能性。比較に使っていない): '
            + "、".join(_e(g.display_label) for g in incomplete) + "</p>"
        )
    legend = "".join(f"<tr><th>C{i}</th><td>{_e(g.display_label)}</td></tr>" for i, g in enumerate(conds, 1))
    parts.append('<div class="legend"><table class="mini"><caption>条件 (全モデル共通の項目)</caption>'
                 + legend + "</table></div>")

    head1 = '<th rowspan="2">組合せ</th>' + "".join(f'<th rowspan="2">C{i}</th>' for i in range(1, len(conds) + 1))
    head1 += "".join(f'<th colspan="{len(models)}" class="grp">{_e(g.display_label)}</th>' for g in acts)
    head2 = "".join(f'<th class="model">{_e(titles.get(k, k))}</th>' for _ in acts for k in models)
    body = []
    for n, group in enumerate(result.groups, 1):
        diff = " diff" if group.has_conflict else ""
        cells = [f"<th>{n}</th>"] + [
            f'<td class="yn">{_e(group.condition_display.get(g.group_id, ""))}</td>' for g in conds
        ]
        for g in acts:
            cls = "c-value" if g.group_id in group.conflicting_action_groups else "c-exact"
            for key in models:
                entries = [e for e in group.entries if e.table_key == key]
                if not entries:
                    cells.append('<td class="c-failed missing">(なし)</td>')
                    continue
                text = " / ".join(
                    f'{_e(e.action_values.get(g.group_id, ""))}<span class="rid">{_e(e.rule_id)}</span>'
                    for e in entries
                )
                cells.append(f'<td class="{cls}">{text}</td>')
        body.append(f'<tr class="rule{diff}">' + "".join(cells) + "</tr>")
    parts.append(
        '<div class="scroll"><table class="cmp"><thead><tr>' + head1 + "</tr><tr>" + head2
        + "</tr></thead><tbody>" + "".join(body) + "</tbody></table></div>"
    )
    return "".join(parts), counts


# ------------------------------------------------------------- 1仕様分・全体

def _models_html(record: dict) -> str:
    rows = []
    for r in record.get("results") or []:
        ok = r.get("status") == "ok"
        status = "成功" if ok else _e(_first_line(r.get("error", "")) or "失敗")
        tokens = r.get("total_tokens") or 0
        rows.append(
            f'<tr><th>{_e(r.get("model_name") or r.get("model_id", ""))}</th><td>{_e(r.get("model_id", ""))}</td>'
            f'<td class="{"" if ok else "bad"}">{status}</td>'
            f'<td class="num">{float(r.get("elapsed_sec") or 0):.1f}</td><td class="num">{tokens:,}</td></tr>'
        )
    return ('<table class="mini wide"><thead><tr><th>モデル</th><th>ID</th><th>状態</th><th>秒</th><th>トークン</th>'
            "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>")


def _tables_html(record: dict) -> str:
    """各モデルの完成した DT (Markdown) を HTML の表で並べる."""
    from services.decision_table_parser import DecisionTableParseError, parse_decision_table

    blocks = []
    for r in record.get("results") or []:
        name = _e(r.get("model_name") or r.get("model_id", ""))
        content = r.get("content", "") if r.get("status") == "ok" else ""
        try:
            table = parse_decision_table(content)
        except DecisionTableParseError:
            blocks.append(f"<h4>{name}</h4><pre>{_e(content or r.get('error', ''))}</pre>")
            continue
        head = "<tr><th>区分</th><th>記述</th>" + "".join(f"<th>{_e(x)}</th>" for x in table.rule_ids) + "</tr>"
        rows = "".join(
            f'<tr><td>{"条件部" if row.category == "condition" else "動作部"}</td><th class="label">{_e(row.label)}</th>'
            + "".join(f'<td class="yn">{_e(v)}</td>' for v in row.values) + "</tr>"
            for row in table.rows
        )
        blocks.append(f'<h4>{name}</h4><div class="scroll"><table class="dt">{head}{rows}</table></div>')
    return "".join(blocks)


def _record_section(index: int, record: dict, run_dir: str) -> tuple[str, dict]:
    method = record.get("generation_method") or "conventional"
    is_fw = method == METHOD_COMMON_FRAMEWORK
    body, counts = _framework_section(record) if is_fw else _conventional_section(record)
    meta = record.get("source_meta") or {}
    fw_source = record.get("framework_source") or {}
    info = [
        ("実行日時", (record.get("started_at") or "").replace("T", " ")),
        ("方式", "新方式 (共通DT枠組み)" if is_fw else "従来方式"),
        *[(k, meta.get(k, "")) for k in _META_KEYS if meta.get(k)],
        ("抽出モデル", record.get("extraction_model", "")),
        ("枠組み", fw_source.get("framework_id", "") + (" (修正版)" if fw_source.get("edited") else "")),
        ("フォルダ", run_dir or record.get("output_dir", "")),
    ]
    if record.get("aborted_reason"):
        info.append(("中断", record["aborted_reason"]))
    info_html = "".join(f"<tr><th>{_e(k)}</th><td>{_e(v)}</td></tr>" for k, v in info if v)
    html_text = (
        f'<section id="s{index}"><h2>{_e(_title_of(record, run_dir))}</h2>'
        f'<table class="mini info">{info_html}</table>'
        f'<details><summary>要求仕様</summary><pre class="req">{_e(record.get("requirements", ""))}</pre></details>'
        f"<details><summary>生成モデル</summary>{_models_html(record)}</details>"
        f"<h3>比較</h3>{body}"
        f"<details><summary>各モデルの Decision Table</summary>{_tables_html(record)}</details>"
        '<p class="top"><a href="#top">↑ 目次へ</a></p></section>'
    )
    return html_text, counts


_CSS = """
:root{--bg:#fff;--fg:#1d1d1f;--muted:#666;--line:#d0d4da;--head:#f2f4f7;
--exact:#fff;--semantic:#e3f4e1;--value:#ffd3d3;--applic:#ffe2b8;--failed:#e4e4e4;--excluded:#cfd6e3;--warn:#b45309}
@media (prefers-color-scheme:dark){:root{--bg:#17181a;--fg:#e8e8ea;--muted:#a0a3a8;--line:#3a3d42;--head:#24262a;
--exact:#17181a;--semantic:#1f3a24;--value:#5a2224;--applic:#5a3d16;--failed:#2e3033;--excluded:#2c3445;--warn:#f59e0b}}
*{box-sizing:border-box}
body{margin:0;padding:16px 24px 48px;background:var(--bg);color:var(--fg);
font-family:"Yu Gothic UI","Meiryo",system-ui,sans-serif;font-size:14px;line-height:1.5}
h1{font-size:20px;margin:0 0 4px}h2{font-size:17px;margin:0 0 8px;border-left:4px solid #4a78c2;padding-left:8px}
h3{font-size:15px;margin:16px 0 6px}h4{margin:12px 0 4px;font-size:14px}
section{border-top:1px solid var(--line);padding-top:16px;margin-top:24px}
.muted,.note{color:var(--muted)}.note{margin:4px 0}
table{border-collapse:collapse}th,td{border:1px solid var(--line);padding:3px 7px;vertical-align:top}
thead th,table.mini th,table.dt th{background:var(--head)}
table.mini{margin:4px 12px 8px 0}table.mini caption{text-align:left;font-weight:bold;padding:2px 0}
table.mini th{text-align:left;white-space:nowrap}
.legend{display:flex;flex-wrap:wrap;align-items:flex-start}
.scroll{overflow-x:auto;max-width:100%}
table.cmp th.model{font-weight:normal;font-size:12px;max-width:160px}
table.cmp td{white-space:nowrap}td.yn{text-align:center}td.num{text-align:right}
th.label{text-align:left;font-weight:normal}
.c-exact{background:var(--exact)}.c-semantic{background:var(--semantic)}.c-value{background:var(--value)}
.c-applic{background:var(--applic)}.c-failed{background:var(--failed)}.c-excluded{background:var(--excluded)}
td.cat{white-space:nowrap;font-size:12px}td.missing{color:var(--muted)}td.bad{color:#c0392b}
.warn{color:var(--warn);cursor:help}.rid{color:var(--muted);font-size:11px;margin-left:3px}
.chips{margin:4px 0}.chip{display:inline-block;border:1px solid var(--line);border-radius:10px;padding:0 9px;margin:0 6px 4px 0}
pre{white-space:pre-wrap;background:var(--head);padding:8px;border-radius:4px}
details{margin:6px 0}summary{cursor:pointer;color:#4a78c2}
.controls{position:sticky;top:0;background:var(--bg);padding:6px 0;border-bottom:1px solid var(--line);z-index:2}
.controls label{margin-right:16px}
body.diff-only tr.rule:not(.diff){display:none}body:not(.show-excluded) tr.excluded{display:none}
table.toc td,table.toc th{font-size:13px}.top{font-size:12px}
@media print{.controls{display:none}details{display:block}}
"""

_JS = """
function bind(id,cls){var c=document.getElementById(id);c.addEventListener('change',function(){
document.body.classList.toggle(cls,c.checked)});document.body.classList.toggle(cls,c.checked)}
bind('diffOnly','diff-only');bind('showExcluded','show-excluded');
document.getElementById('openAll').addEventListener('click',function(){
var d=document.querySelectorAll('details'),open=!d[0]||!d[0].open;d.forEach(function(x){x.open=open})});
"""


def render_report(records: list[tuple[dict, str]], title: str = "比較結果") -> str:
    """(results.json の内容, フォルダ) のリストから HTML 全体を作る."""
    sections, toc = [], []
    for index, (record, run_dir) in enumerate(records, start=1):
        section, counts = _record_section(index, record, run_dir)
        sections.append(section)
        is_fw = (record.get("generation_method") or "conventional") == METHOD_COMMON_FRAMEWORK
        ok = sum(1 for r in record.get("results") or [] if r.get("status") == "ok")
        total = len(record.get("results") or [])
        diff_value = counts.get(CATEGORY_VALUE_MISMATCH, 0)
        diff_applic = counts.get(CATEGORY_APPLICABILITY_MISMATCH, "-" if not is_fw else 0)
        rules = sum(v for k, v in counts.items() if k != CATEGORY_EXCLUDED) if is_fw else "-"
        toc.append(
            f'<tr><td class="num">{index}</td><td><a href="#s{index}">{_e(_title_of(record, run_dir))}</a></td>'
            f'<td>{"新方式" if is_fw else "従来方式"}</td><td>{_e((record.get("started_at") or "").replace("T", " "))}</td>'
            f'<td class="num">{ok} / {total}</td><td class="num">{rules}</td>'
            f'<td class="num c-value">{diff_value}</td><td class="num c-applic">{diff_applic}</td></tr>'
        )
    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    toc_html = (
        '<table class="mini toc wide"><thead><tr><th>#</th><th>仕様</th><th>方式</th><th>実行日時</th>'
        "<th>成功モデル</th><th>ルール数</th><th>動作結果の不一致</th><th>適用可否の不一致</th></tr></thead><tbody>"
        + "".join(toc) + "</tbody></table>"
    )
    return (
        "<!doctype html><html lang=\"ja\"><head><meta charset=\"utf-8\">"
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{_e(title)}</title><style>{_CSS}</style></head><body id=\"top\">"
        f"<h1>{_e(title)}</h1><p class=\"muted\">{len(records)} 件 / 作成 {generated} / "
        "Decision Table Experiment Tool が results.json から作成 (従来方式の比較に表記ゆれの手動統合は反映されません)</p>"
        '<div class="controls"><label><input type="checkbox" id="diffOnly"> 不一致のルール (組合せ) のみ表示</label>'
        '<label><input type="checkbox" id="showExcluded" checked> 除外した組合せも表示</label>'
        '<button type="button" id="openAll">折りたたみをすべて開く / 閉じる</button></div>'
        + (toc_html if len(records) > 1 else "")
        + "".join(sections)
        + f"<script>{_JS}</script></body></html>\n"
    )


def write_report(path: Path, records: list[tuple[dict, str]], title: str = "比較結果") -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report(records, title), encoding="utf-8")
    return path


def _load(run_dir: Path) -> tuple[dict, str] | None:
    try:
        return json.loads((run_dir / "results.json").read_text(encoding="utf-8")), str(run_dir)
    except (OSError, ValueError):
        return None


def write_for_folder(folder: Path) -> list[Path]:
    """仕様フォルダなら comparison.html を、batch_ フォルダなら全仕様分 + 各仕様フォルダの分を書く."""
    folder = Path(folder)
    written = []
    if (folder / "results.json").exists():
        loaded = _load(folder)
        if loaded:
            written.append(write_report(folder / REPORT_FILE, [loaded], f"比較結果 - {_title_of(*loaded)}"))
        return written
    children = sorted(p.parent for p in folder.glob("*/results.json"))
    records = [r for r in (_load(c) for c in children) if r]
    for record in records:
        written.append(write_report(Path(record[1]) / REPORT_FILE, [record], f"比較結果 - {_title_of(*record)}"))
    if records:
        written.append(write_report(folder / REPORT_FILE, records, f"比較結果 - {folder.name}"))
    return written


def main(argv: list[str]) -> int:
    from utils import file_manager

    if not argv:
        print(__doc__)
        return 1
    if argv == ["--all"]:
        root = file_manager.OUTPUTS_DIR
        folders = sorted(p for p in root.iterdir() if p.is_dir() and p.name not in ("_cache", "exports", "token_usage"))
    else:
        folders = [Path(a) for a in argv]
    count = 0
    for folder in folders:
        written = write_for_folder(folder)
        count += len(written)
        if written and folder.name.startswith("batch_"):
            print(f"{folder / REPORT_FILE} (+ 各仕様 {len(written) - 1} 件)")
        elif written:
            print(written[0])
    print(f"{count} 件書き出しました")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
