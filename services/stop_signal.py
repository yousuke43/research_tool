"""実行の停止信号. 立ったら新しい API リクエストを送らない (抽出・各モデルの生成・各バッチの前で確認する).

停止の理由は2種類:
- key_limit: API キーの利用上限・残高不足 (自動で立つ。従来どおり stop_event.set() で立てる)
- user:      ユーザーが「停止」を押した (stop_event.set(KIND_USER))

送信済みのリクエストは取り消せない (応答を待って保存する。トークンも消費される)。
"""

from __future__ import annotations

import threading

KIND_KEY_LIMIT = "key_limit"
KIND_USER = "user"

KEY_LIMIT_ABORT_MESSAGE = "APIキーの利用上限 (または残高不足) に達したため、新しいリクエストの送信を停止しました"
USER_ABORT_MESSAGE = "ユーザーが停止したため、新しいリクエストの送信を停止しました"
KEY_LIMIT_SKIPPED = "APIキーの利用上限に達したため実行を中止しました (未実行)"
USER_SKIPPED = "ユーザーが停止したため実行していません (未実行)"


class StopSignal(threading.Event):
    def __init__(self) -> None:
        super().__init__()
        self.kind = ""

    def set(self, kind: str = KIND_KEY_LIMIT) -> None:  # noqa: A003 (threading.Event.set を拡張)
        if not self.is_set():
            self.kind = kind
        super().set()


def stopped_by_user(event: threading.Event | None) -> bool:
    return event is not None and event.is_set() and getattr(event, "kind", "") == KIND_USER


def abort_message(event: threading.Event | None) -> str:
    return USER_ABORT_MESSAGE if stopped_by_user(event) else KEY_LIMIT_ABORT_MESSAGE


def skipped_message(event: threading.Event | None) -> str:
    return USER_SKIPPED if stopped_by_user(event) else KEY_LIMIT_SKIPPED
