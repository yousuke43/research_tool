# 実装 (論文「実装」章の下書き)

本書は、要求仕様から複数の LLM にデシジョンテーブル (Decision Table, 以下 DT) を生成させ、
モデル間の解釈の差異を検出する実験ツールの実装をまとめたものである。
操作方法は README.md にあるため、本書では **何をどの順で処理しているか** と **それを担うスクリプト** を中心に述べる。

本文中の関数名・定数名は、執筆時点 (2026-11-26) のコードに対応している。

---

## 1. 概要

### 1.1 ツールの目的

要求仕様の記述に不足や曖昧さがあると、読み手によって解釈が分かれる。
本ツールは、同じ要求仕様を複数の LLM に読ませて DT を作らせ、**同じ条件の組合せに対して動作結果が食い違う箇所** を
「解釈が分かれうる箇所 (記述不足の候補)」として検出する。

### 1.2 二つの生成方式

| 方式 | 概要 | 位置づけ |
| --- | --- | --- |
| 従来方式 | 各 LLM が条件部も含めた DT 全体を Markdown で自由に生成する | 初期の方式 (比較のため残している) |
| 新方式 (共通DT枠組み＋動作結果補完) | 条件の組合せをプログラムで固定し、全 LLM に同じ枠組みを渡して **動作結果だけ** を JSON で返させる | 本研究の提案方式 |

従来方式では、LLM ごとに条件の書き方・ルールの数・`-` (どちらでもよい) によるルールのまとめ方が異なる。
そのため、比較の前に表どうしを対応付ける必要があり、**DT の作り方の違い (生成の誤差) が解釈の違いに混ざる** という問題があった。
新方式は、条件部をすべてのモデルで共通にすることで、モデル間の差が **動作結果の判断の差だけ** になるようにしたものである。

---

## 2. 開発環境

| 項目 | 内容 |
| --- | --- |
| 言語 | Python 3.13 |
| GUI | PySide6 6.11 (Qt for Python) |
| LLM の呼び出し | OpenRouter API (`https://openrouter.ai/api/v1/chat/completions`)。HTTP 通信は requests 2.34 |
| 入力の読み込み | openpyxl 3.1 (Excel の仕様一覧) |
| 設定 | python-dotenv (`.env` の API キー)、`config/settings.json` (使用モデル・生成設定) |
| テスト | unittest (API を呼ばないモックのテスト 71 件) |
| 規模 | 本体 約 9,400 行、テスト 約 1,700 行 |

OpenRouter は複数社の LLM を同じ形式の API で呼べる中継サービスである。
これを使うことで、モデル ID (`openai/gpt-4o`、`anthropic/claude-sonnet-4` など) を差し替えるだけで、異なる提供元のモデルを同じ条件で比較できる。

---

## 3. システム構成

### 3.1 層構成

ツールは「画面 (ui)」「処理 (services)」「データ構造・入出力 (models / utils)」の 3 層に分かれる。
DT の生成・検証・比較の中核ロジックは Qt にも API にも依存しない関数として実装した。
そのため、画面を起動せずに単体でテストできる。

```
┌──────────────────────── ui/ (PySide6) ────────────────────────┐
│ main_window  batch_dialog  framework_dialog  exclusion_editor │
│ comparison_view  framework_comparison_view  history_dialog ...│
└───────────────────────────────┬───────────────────────────────┘
                                │ QThread で処理を呼ぶ
┌──────────────────────── services/ ────────────────────────────┐
│ 実行制御   experiment_runner / batch_runner / pipeline         │
│            step_runner / stop_signal                           │
│ LLM 呼出   openrouter_client / extraction_service             │
│            generation_service / framework_generation_service  │
│            additional_description_service                     │
│ 中核処理   dt_framework (枠組み生成・検証・DT 組立)             │
│ (Qt非依存) framework_comparison / table_comparison             │
│            decision_table_parser                               │
│ 記録       framework_store / result_cache / result_export      │
│            token_usage                                         │
└───────────────────────────────┬───────────────────────────────┘
┌──────────── models/ ・ utils/ ・ prompts/ ────────────────────┐
│ データ構造 (Experiment, DecisionTable)、設定・ファイル入出力、 │
│ Excel 読み込み、プロンプトのテンプレート (.txt)                │
└───────────────────────────────────────────────────────────────┘
```

### 3.2 スクリプト一覧

**画面 (ui/)**

| ファイル | 役割 |
| --- | --- |
| `main.py` | エントリポイント。`QApplication` とメイン画面を起動する |
| `ui/main_window.py` | メイン画面。要求仕様の入力・生成方式の選択・実行・停止・結果表示 |
| `ui/settings_dialog.py` | 抽出モデル・生成モデル・生成設定の選択 |
| `ui/batch_dialog.py` | `data/` の仕様 (テキスト・Excel の行) の一括実行。実行モード (①枠組みの作成のみ / ②承認済み枠組みで生成) の選択 |
| `ui/framework_dialog.py` | 共通DT枠組みの確認・修正・承認 |
| `ui/exclusion_editor.py` | 論理的に成立しない条件組合せの除外パターンの編集とプレビュー |
| `ui/framework_comparison_view.py` | 「共通DT比較」タブ (新方式のルール単位比較) |
| `ui/comparison_view.py` | 「比較 (縦)」「比較 (横)」タブ (従来方式も含む表どうしの比較) |
| `ui/stacked_tables_view.py` | 各モデルの DT をそのまま縦に並べる表示 |
| `ui/history_dialog.py` | 過去の実行結果の一覧・再表示・CSV 書き出し |
| `ui/additional_description_dialog.py` | 解釈の分かれを解消する追加記述案の作成 |

**処理 (services/)**

| ファイル | 役割 |
| --- | --- |
| `services/experiment_runner.py` | 単発実行 1 回分をバックグラウンドで実行する |
| `services/batch_runner.py` | 複数仕様を並列に実行する (既定 3 仕様、最大 8)。実行モードの切り替え |
| `services/pipeline.py` | 仕様 1 件分の処理 (抽出 → 方式別の生成 → 比較)。単発・一括の両方から使う |
| `services/step_runner.py` | 抽出・生成 1 回分の実行 (時間計測・例外処理・結果の再利用) |
| `services/openrouter_client.py` | OpenRouter との HTTP 通信。**HTTP を扱うのはこのファイルだけ** |
| `services/extraction_service.py` | 決定項目 (条件・動作) の抽出 |
| `services/generation_service.py` | 従来方式の DT 生成 |
| `services/framework_generation_service.py` | 新方式の動作結果補完 (1 モデル分。バッチ分割・検証を含む) |
| `services/dt_framework.py` | **新方式の中核**。抽出結果の解析、条件組合せの生成、除外、プロンプト部品の作成、応答の検証、Markdown DT の組み立て |
| `services/framework_comparison.py` | 新方式の比較。ルール ID 単位でモデル間の値を比較し区分を判定する |
| `services/decision_table_parser.py` | Markdown の DT を構造化データに変換する |
| `services/table_comparison.py` | DT どうしの比較 (記述の正規化・対応付け・条件組合せ単位の比較) |
| `services/framework_store.py` | 確認・承認用の枠組みの保存と検索 (`frameworks/`) |
| `services/result_cache.py` | 成功した結果の保存と再利用 (`outputs/_cache/`) |
| `services/result_export.py` | 解析用 CSV (`summary.csv` / `rule_results.csv`) の書き出し |
| `services/comparison_report.py` | 比較結果をブラウザで開ける HTML 1 ファイル (`comparison.html`) に書き出す |
| `services/token_usage.py` | ツール全体のトークン使用量の記録と集計 (`outputs/token_usage/`) |
| `services/stop_signal.py` | 停止の合図 (利用者の停止・API 上限超過) の共有 |
| `services/additional_description_service.py` | 差異の文章化と追加記述案の生成 |
| `services/model_service.py` | OpenRouter のモデル一覧の取得・キャッシュ |

**その他**

| ファイル | 役割 |
| --- | --- |
| `prompts/extract.txt` | 抽出プロンプト |
| `prompts/generate.txt` | 従来方式の生成プロンプト |
| `prompts/generate_framework.txt` | 新方式の動作結果補完プロンプト |
| `prompts/additional_description.txt` | 追加記述案のプロンプト |
| `models/experiment.py` | 実験 1 件 (`Experiment`) と生成結果 (`GenerationResult`) のデータ構造 |
| `models/decision_table.py` | DT のデータ構造 (`DecisionTable` / `DecisionRow`) |
| `utils/excel_specs.py` | Excel の仕様一覧の読み込み |
| `utils/file_manager.py` | プロンプトの読み込み、結果の保存、過去の結果の読み込み |
| `utils/config_manager.py` | `.env`・`settings.json`・各フォルダのパス |
| `tests/` | API を呼ばないテスト (モッククライアントで LLM の応答を差し替える) |

---

## 4. 処理の流れ

### 4.1 全体の流れ (新方式)

新方式は、人が枠組みを確認するために **2 段階** に分けて実行する。

```
                   【段階①: 枠組みの作成】                  【確認】              【段階②: 生成と比較】
要求仕様 ──▶ 抽出 LLM ──▶ 条件・動作項目 ──▶ 全組合せ生成 ──▶ 人が確認・除外・承認 ──▶ 全生成 LLM に同じ枠組み
            (1 回)          (JSON)          (プログラム)      (LLM は使わない)          ──▶ 動作結果 (JSON)
                                                                                      ──▶ 検証 ──▶ DT 組立
                                                                                      ──▶ ルール単位の比較
```

| 段階 | LLM | 処理 | 主なスクリプト |
| --- | --- | --- | --- |
| ① 抽出 | 抽出モデル 1 回 | 要求仕様から条件項目と動作項目を JSON で抽出 | `extraction_service.py` |
| ① 枠組み生成 | 使わない | 条件 n 個の Y/N 全組合せ 2^n 通りを生成し、下書きとして保存 | `dt_framework.build_framework()`、`framework_store.py` |
| 確認・除外・承認 | 使わない | 人が抽出項目を確認・修正し、成立しない組合せを除外して承認 | `framework_dialog.py`、`exclusion_editor.py` |
| ② 動作結果補完 | 生成モデルごとに 1 回 (最大 4 並列) | 承認済み枠組みを全モデルに渡し、各ルールの動作結果を JSON で受け取る | `framework_generation_service.py` |
| ② 検証・組立 | 使わない | JSON を検証し、枠組みに値を埋め込んで Markdown DT にする | `dt_framework.validate_fill_response()`、`to_markdown()` |
| ② 比較 | 使わない | 同じルール ID どうしでモデル間の値を比較し、区分を判定 | `framework_comparison.compare_fills()` |

確認を挟まずに①から②まで続けて実行するモードもある (`batch_runner.MODE_FULL`)。

### 4.2 従来方式の流れ

```
要求仕様 ──▶ 抽出 LLM ──▶ 決定項目 ──▶ 各生成 LLM が DT 全体を Markdown で生成
                                     ──▶ Markdown を解析 ──▶ 記述の対応付け ──▶ 条件組合せ単位の比較
```

---

## 5. 各処理の詳細

### 5.1 LLM の呼び出し方 (共通)

すべての段階で、LLM には **1 つの user メッセージ (プレーンテキスト) だけ** を送る (`openrouter_client.OpenRouterClient.chat()`)。

```json
{
  "model": "openai/gpt-4o",
  "messages": [{"role": "user", "content": "<プロンプト全文>"}],
  "max_tokens": 32000
}
```

- system メッセージ・temperature・`response_format` は送らない (各モデルの既定値のまま)。
- `max_tokens` は新方式の補完だけで送る (既定 32000)。推論 (reasoning) トークンも上限に含まれるモデルがあるため、大きめにしている。
- プロンプトは `prompts/*.txt` のテンプレートの `{requirements}` などのプレースホルダを単純に置換して作る。ファイルを添付するのではなく、項目は JSON、条件組合せは Markdown の表として本文に埋め込む。
- テンプレートからプレースホルダが消えている場合はエラーにする (要求仕様を送り忘れる事故を防ぐため)。
- 応答からは本文と、トークン数 (入力・出力・推論・合計) を取り出す。応答が空の場合はエラーにする。
  `finish_reason` が `length` なら「出力上限に達した」と分かるメッセージにする。
- 通信のタイムアウトは 180 秒である。自動の再試行はしない (失敗した処理は再実行で送り直す。5.8 節)。

### 5.2 段階①: 決定項目の抽出

`prompts/extract.txt` に要求仕様を入れて抽出モデルに送る。抽出させるのは次の 2 種類の項目である。

- **条件 (conditions)**: 判定に使う条件の文 (例:「会員である」)
- **動作 (actions)**: 次の 2 種類に分ける
  - `type: "value"`: 最終料金など最終的な値。`valueType` は `int` / `float` / `string`。割引の適用など途中の処理は動作にしない
  - `type: "action"`: 「記念品を渡す」など、実行するかどうか自体が結果になるもの。DT では `X` / `-` で表す

抽出結果の例:

```json
{
  "conditions": ["会員である", "来場回数が5回以上である", "来場回数が10回以上である"],
  "actions": [
    {"name": "最終料金", "type": "value", "valueType": "int"},
    {"name": "記念品を渡す", "type": "action"}
  ]
}
```

応答の解析 (`dt_framework.parse_decision_items()`) では、まず ```` ```json ```` の囲みや前後の説明文を取り除いて JSON を取り出す (`extract_json_text()`)。
そのうえで次を検査する。

- `conditions` と `actions` が配列であり、どちらも 1 件以上ある
- `type` と `valueType` が定義された値である
- 動作項目名が重複していない

### 5.3 段階①: 共通DT枠組みの生成

`dt_framework.build_framework()` が、抽出した条件 n 個の Y/N の全組合せ 2^n 通りを `itertools.product(("Y", "N"), repeat=n)` で生成する。
この段階では LLM を使わない。

- ルール ID は R1 = すべて Y、…、最後 = すべて N の順に固定する。
- 論理的に成立しない組合せも機械的には除かない。`-` によるルールの統合もしない。
- 条件数の上限は既定 6 (64 ルール) である。超える場合は警告を出し、生成に進まない。
- 作った枠組みは `frameworks/<仕様名>/<枠組みID>.json` に **下書き** として保存する (`framework_store.py`)。
  - 同じ場所に、人が確認するための `.md` も保存する。
  - JSON には次を記録する: 要求仕様の本文と SHA-256、抽出モデル、抽出の生の出力、抽出プロンプト、状態 (下書き / 承認済み)、承認日時、メモ。

組合せの生成方式は `COMBINATION_STRATEGIES` に登録する形にしてあり、将来は全組合せ以外の削減方式も追加できる。

### 5.4 確認・除外・承認

人が「共通DT枠組み」画面 (`ui/framework_dialog.py`) で抽出項目と条件組合せ表を確認し、承認する。

- **抽出項目の修正**: 誤りがあれば JSON を直して新しい版を作る。元の版は残し、新しい版には `edited` と `parent_id` を付ける。
- **組合せの除外** (`ui/exclusion_editor.py`、`dt_framework.apply_exclusions()`):
  - 各条件に `Y` / `N` / `-` (どちらでもよい) を指定した除外パターンと、その **理由 (必須)** を登録する。パターンに一致する組合せは LLM に渡さない。
  - 例: 「来場回数が5回以上 = N かつ 10回以上 = Y」は成立しないので、パターン `- N Y` で除外する。
- **ルール ID は振り直さない**: 除外後も R1, R2, R4, R5 … のように元の番号のまま残す。これにより、除外の内容を変えても ID の意味が変わらず、版や仕様をまたいで比較できる。
- 除外した組合せは比較結果に「除外 (LLM 未使用)」として記録する。LLM が「適用不可」と判断したものとは区別する。
- **除外の対象**: 包含関係や排他関係によって論理的に成立しない組合せだけにする。割引の併用可否のように解釈によって結果が変わりうる組合せは研究の対象なので、除外しない。

段階②では、仕様名 (番号・テーマ・区分・解釈揺れ) が一致する **最新の承認済み枠組み** を使う (`framework_store.find_approved()`)。
枠組みを作った後に要求仕様の本文を書き換えた場合も、仕様名が同じならその枠組みを使う。このとき生成モデルには現在の本文を渡し、
本文が変わったことを `framework_source.requirements_changed` に記録する。

### 5.5 段階②: 動作結果の補完

`framework_generation_service.fill_framework()` が、`prompts/generate_framework.txt` に次の 4 つを埋め込み、全生成モデルに同じ文面を送る。

| プレースホルダ | 中身 | 形式 | 作成する関数 |
| --- | --- | --- | --- |
| `{requirements}` | 要求仕様の本文 | テキスト | — |
| `{decision_items}` | 承認済み枠組みの抽出項目 (修正版なら修正後) | JSON | `DecisionItems.to_json()` |
| `{rule_table}` | 条件の一覧 (C1, C2, …) と、残ったルールの Y/N 表 | Markdown の表 | `rule_table_markdown()` |
| `{output_example}` | 返してほしい JSON の形 (先頭 2 ルール分) | JSON | `output_example_json()` |

条件組合せの表は次のような形で渡す。

```
| ルール | C1 | C2 | C3 |
|---|---|---|---|
| R1 | Y | Y | Y |
| R2 | Y | Y | N |
| R4 | Y | N | N |
...
```

モデルには次の形の JSON だけを返させる。

```json
{"results": [
  {"rule_id": "R1", "actions": {"最終料金": 4000, "記念品を渡す": "X"}},
  {"rule_id": "R2", "actions": {"最終料金": 4000, "記念品を渡す": "-"}}
]}
```

プロンプトでは主に次を指示している。

- ルール ID・条件・動作項目を変更・追加・削除しない。
- 各ルールは独立して判断する。
- 記述不足で複数の解釈がありうる場合も、最も妥当な解釈を 1 つ選んで答える (省略・`null` は不可)。
- 条件どうしが論理的に同時成立しない場合だけ `"不"` (適用不可) を返す。
- 値が確定しない変数を含む場合は、変数を使った計算式を文字列で返す。

設計上の工夫:

- 1 リクエストのルール数の上限は既定 64 である。超える場合はルールを分割して複数回送り、最後に統合する (`split_batches()` / `merge_batch_values()`)。バッチをまたいでも、ルール ID と条件組合せは変わらない。
- 生成モデルは 1 仕様あたり最大 4 並列で呼ぶ (`pipeline.MAX_PARALLEL`、`ThreadPoolExecutor`)。

### 5.6 段階②: 応答の検証と DT の組み立て

`dt_framework.validate_fill_response()` が、モデルの生の応答を検証する。

**エラー (そのモデルを「形式不正」とする)**

| 検査 | 例 |
| --- | --- |
| JSON として読めない | 途中で切れた応答 |
| `results` 配列が無い | `{"error": "…"}` だけを返した |
| ルール ID の欠落・重複・未定義 | `ルールID が不足しています (1 件): R8` |
| 除外したルール ID を返した | `除外したルールID R7 が含まれています` |
| 動作項目の欠落・未定義 | 動作項目名を言い換えた |
| 値が無い | `null`、空文字 |

**警告 (エラーにせず値を使う)**

| 内容 | 扱い |
| --- | --- |
| 数字だけの文字列 (`"4,500"`) | 全角半角を揃え (NFKC 正規化)、カンマを除いて数値に変換する |
| 型に合わない値 (int 型の項目に `"0.9P"` など) | 返ってきたまま使い、比較結果に型不一致の印を付ける |
| `"不"` | 「適用不可」として扱う (`NOT_APPLICABLE_ALIASES`) |

**型を検査しない理由**: 変数を含む仕様では、整数型の項目でもモデルが計算式 (`"0.9P-500"`) を返すことがある。
これを不合格にすると比較の対象から外れてしまうため、型の違いは警告にとどめて比較に含めることにした。

検証を通った値は、枠組みに埋め込んで従来方式と同じ形の Markdown DT にする (`to_markdown()`)。
DT の形式を揃えたことで、従来方式向けの比較画面もそのまま使える。

```
| 区分 | 記述 | R1 | R2 | R4 | R5 | R6 | R8 |
|---|---|---|---|---|---|---|---|
| 条件部 | 会員である | Y | Y | Y | N | N | N |
| 条件部 | 来場回数が5回以上である | Y | Y | N | Y | Y | N |
| 条件部 | 来場回数が10回以上である | Y | N | N | Y | N | N |
| 動作部 | 最終料金 | 4000 | 4000 | 4500 | 4500 | 4500 | 5000 |
| 動作部 | 記念品を渡す | X | - | - | X | - | - |
```

### 5.7 モデル間の比較

#### 新方式 (`framework_comparison.compare_fills()`)

条件組合せが全モデルで共通なので、**同じルール ID・同じ動作項目どうし** の値を直接比較できる。
各セル (ルール × 動作項目) を次の区分に分類する (`classify_values()`)。

| 区分 | 判定 |
| --- | --- |
| 完全一致 | 全モデルの値が JSON として同一 |
| 意味的一致 | 表記だけが違う (`3750` と `"3,750"`、`"3750円"` など)。NFKC 正規化・空白とカンマの除去・末尾の「円」の除去の後、数値なら数値として比較する (`semantic_key()`) |
| 動作結果の不一致 | 正規化しても値が異なる |
| 適用可否の不一致 | 一部のモデルだけが「適用不可」と答えた |
| 生成失敗・形式不正 | 比較できる値が 2 つ未満 |
| 除外 (LLM 未使用) | 人が除外した組合せ |

ルール全体の区分は、そのルールの動作項目の中で最も重い区分とする (完全一致 < 意味的一致 < 動作結果の不一致 < 適用可否の不一致 < 生成失敗)。
「動作結果の不一致」と「適用可否の不一致」が、解釈が分かれた箇所の候補になる。不一致が解釈の差によるものか計算ミスによるものかは自動では判定しない。

形式不正のモデルでも、取り出せた値があれば比較に含める (`partial_models`)。
そのルールの値が無い場合だけ、そのセルを比較から外す。
値を 1 つも取り出せないモデル (API エラー・`{"error": …}` のみ) は比較の対象外とする (`failed_models`)。

#### 従来方式 (`table_comparison.py`)

各モデルの DT は行の記述やルールの数が異なるため、次の手順で比較する。

1. Markdown の表を条件部・動作部の行に分解する (`decision_table_parser.parse_decision_table()`)。
2. 記述の空白・改行の差を無視して、同じ項目どうしを対応付ける (`align_labels()`)。自動で対応付けられない表記ゆれは、利用者が画面で統合する (Union-Find で管理)。
3. 対応付けた条件の値の組 (条件組合せ) ごとにルールをまとめ、動作の値が異なるものを不一致とする (`compare_tables()`)。

### 5.8 実行の制御と記録

| 機能 | 内容 | スクリプト |
| --- | --- | --- |
| 並列実行 | 一括実行では仕様を既定 3 件ずつ並列に処理し、各仕様の中で生成モデルを最大 4 並列で呼ぶ | `batch_runner.py`、`pipeline.py` |
| 停止 | 停止ボタンや API の利用上限超過 (HTTP 402 など) を検知すると、以後の新しいリクエストを送らない。送信済みのリクエストは取り消せないので、その応答は保存する | `stop_signal.py` |
| 結果の再利用 | 成功した抽出・生成の結果を、「処理の種類 + モデル ID + 送ったプロンプト全文 + 生成方式」の SHA-256 をキーにして保存する。再実行時はキーが完全に一致する場合だけ API を呼ばずに再利用する。失敗・未実行の処理だけを送り直せる | `result_cache.py` |
| トークン集計 | API を呼ぶたびに、日時・用途・モデル・トークン数・費用・所要時間を `outputs/token_usage/calls.csv` に 1 行追記し、用途別・モデル別・日別の集計を作り直す | `token_usage.py` |
| 再現性の記録 | `results.json` に、使ったプロンプトの本文・生成設定・枠組みの出どころ・ツールの git コミットを保存する | `pipeline.py` |

---

## 6. 保存するデータ

```
frameworks/<仕様名>/<枠組みID>.json, .md        確認・承認用の枠組み (版ごと)
outputs/batch_<日時>_共通DT/
  batch_summary.json                           一括実行全体の設定と各仕様の状態
  summary.csv, rule_results.csv                全仕様分の解析用 CSV
  <仕様名>_<日時>/
    results.json                               実験 1 件の全記録
    framework.json / framework.md              使った枠組み
    raw_responses/<モデル>.txt                  LLM の生の応答
    <モデル>.md                                 完成した DT
    summary.csv, rule_results.csv              この仕様分の CSV
    comparison.html                            比較結果 (ブラウザで閲覧。一括実行フォルダには全仕様分)
outputs/token_usage/                           ツール全体のトークン使用量
outputs/_cache/                                再利用用の成功結果
```

`results.json` に記録する主な内容:

- 要求仕様と、Excel の元情報 (`source_meta`: 番号・テーマ・解釈揺れなど)
- 抽出モデル・生成モデルの ID、抽出項目、枠組み、比較結果 (`framework_comparison`)
- 各モデルの生の応答、検証後の値、検証エラーと警告
- 所要時間、トークン数 (推論トークンを含む)、エラーの種類 (`api_error` / `key_limit` / `invalid_output` / `skipped`)
- 再現のための情報 (プロンプトの本文・生成設定・ツールのバージョン)

解析用の CSV は、Excel や pandas でそのまま集計できる形式 (UTF-8 BOM 付き) にした。

| ファイル | 1 行の単位 | 主な列 |
| --- | --- | --- |
| `summary.csv` | 仕様 × モデル | 状態、時間、トークン数、検証エラー数、区分ごとのルール数 |
| `rule_results.csv` | 仕様 × ルール × モデル × 動作項目 | ルール ID、条件値 (`YNY` など)、値、返ってきた生の値、判定区分、型不一致 |

---

## 7. 入力データ

仕様は `data/` に置いた Excel (`.xlsx`) から 1 行 = 1 件として読み込む (`utils/excel_specs.py`)。

- 読み込むシート: `番号` `区分` `テーマ` `内容` `解釈揺れ` `実行` の列があるシートだけ
- 実行の対象: 区分が「変数追加版」で始まり、かつ「実行」列に `〇` がある行
- LLM に渡すもの: 「内容」列の本文だけ
- 記録だけするもの: 番号・テーマ・解釈揺れ・揺れの内容。`results.json` の `source_meta` に記録し、比較後の分析 (解釈揺れの有無で差が出るか) に使う

テキストファイル (`.txt`) の仕様も、そのまま 1 件として扱える。

---

## 8. テスト

LLM の応答を差し替えるモッククライアントを使い、API を呼ばずに (課金なしで) 次を検証している。テストは 71 件である。

- 全組合せの生成 (網羅性・ルール ID の順序)、除外パターンの適用とルール ID の維持
- 応答 JSON の検証 (欠落・重複・未定義・null・不正 JSON、数字文字列の変換、型不一致を警告として扱うこと)
- モデル間比較の区分判定、形式不正のモデルを含む比較
- バッチ分割と統合、API の上限超過・利用者による停止のときの動作、結果の再利用
- 枠組みの保存・承認・版の管理・仕様名による検索
- 画面の組み立て (オフスクリーン描画)

---

## 9. 論文に載せる図表の候補

| 候補 | 内容 | 出典 |
| --- | --- | --- |
| 図: 処理の流れ | 4.1 節の 2 段階の流れ (抽出 → 枠組み → 確認 → 補完 → 検証 → 比較) | 本書 4.1 |
| 図: システム構成 | 3.1 節の層構成 | 本書 3.1 |
| 表: 従来方式と新方式の違い | 条件部を LLM が作るか、プログラムで固定するか | 本書 1.2 |
| 表: プロンプトに埋め込むもの | 4 つのプレースホルダと形式 | 本書 5.5 |
| 例: 枠組みと完成した DT | テーマパークの例 (条件 3 個 → 8 通り → 除外後 6 ルール) | 本書 5.5〜5.6、README「LLM に渡すもの・返ってくるもの」 |
| 表: 比較の区分 | 完全一致〜適用可否の不一致 | 本書 5.7 |
| 表: 検証のエラーと警告 | 何を不合格にし、何を許容したか | 本書 5.6 |

プロンプトの全文は付録に載せることを勧める (`prompts/extract.txt`、`prompts/generate_framework.txt`)。
実際に送った文面は、各実験の `results.json` の `prompts` にも残っている。
