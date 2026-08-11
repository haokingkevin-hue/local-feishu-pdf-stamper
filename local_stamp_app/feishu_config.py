from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from .engine import StampAppError


DEFAULT_COMMANDS = {
    "start": "开始盖章",
    "submit": "提交盖章",
    "confirm": "确认盖章",
    "cancel": "取消盖章",
    "status": "盖章状态",
    "help": "盖章帮助",
}


@dataclass(frozen=True)
class FeishuSettings:
    app_id: str
    app_secret: str
    allowed_open_ids: tuple[str, ...] = ()
    allowed_chat_ids: tuple[str, ...] = ()
    allow_all_senders: bool = False
    auto_process_on_file: bool = False
    require_confirmation: bool = True
    max_files_per_batch: int = 20
    max_file_mb: int = 30
    max_output_mb: int = 30
    batch_timeout_minutes: int = 60
    queue_size: int = 200
    commands: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_COMMANDS))

    @classmethod
    def load(cls, app_dir: Path) -> "FeishuSettings":
        path = app_dir / "config" / "feishu.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError as exc:
            raise StampAppError(f"缺少飞书配置文件：{path}") from exc
        except (OSError, json.JSONDecodeError) as exc:
            raise StampAppError(f"无法读取飞书配置：{path}\n{exc}") from exc

        configured_commands = payload.get("commands", {})
        commands = dict(DEFAULT_COMMANDS)
        if isinstance(configured_commands, dict):
            for key in commands:
                value = str(configured_commands.get(key, "")).strip()
                if value:
                    commands[key] = value

        settings = cls(
            app_id=(os.getenv("FEISHU_APP_ID") or payload.get("app_id") or "").strip(),
            app_secret=(
                os.getenv("FEISHU_APP_SECRET")
                or payload.get("app_secret")
                or ""
            ).strip(),
            allowed_open_ids=tuple(
                str(item).strip()
                for item in payload.get("allowed_open_ids", [])
                if str(item).strip()
            ),
            allowed_chat_ids=tuple(
                str(item).strip()
                for item in payload.get("allowed_chat_ids", [])
                if str(item).strip()
            ),
            allow_all_senders=bool(payload.get("allow_all_senders", False)),
            auto_process_on_file=bool(payload.get("auto_process_on_file", False)),
            require_confirmation=bool(payload.get("require_confirmation", True)),
            max_files_per_batch=int(payload.get("max_files_per_batch", 20)),
            max_file_mb=int(payload.get("max_file_mb", 30)),
            max_output_mb=int(payload.get("max_output_mb", 30)),
            batch_timeout_minutes=int(payload.get("batch_timeout_minutes", 60)),
            queue_size=int(payload.get("queue_size", 200)),
            commands=commands,
        )
        settings.validate(require_credentials=False)
        return settings

    def validate(self, *, require_credentials: bool) -> None:
        if require_credentials:
            if not self.app_id.startswith("cli_"):
                raise StampAppError(
                    "请在 config/feishu.json 或环境变量 FEISHU_APP_ID 中配置有效 App ID。"
                )
            if not self.app_secret:
                raise StampAppError(
                    "请在 config/feishu.json 或环境变量 FEISHU_APP_SECRET 中配置 App Secret。"
                )
        # An empty whitelist is a safe discovery mode: every sender is rejected,
        # but the reply includes that sender's own open_id for administrator setup.
        if not 1 <= self.max_files_per_batch <= 100:
            raise StampAppError("max_files_per_batch 必须在 1 到 100 之间。")
        if not 1 <= self.max_file_mb <= 100:
            raise StampAppError("max_file_mb 必须在 1 到 100 之间。")
        if not 1 <= self.max_output_mb <= 30:
            raise StampAppError("max_output_mb 必须在 1 到 30 之间。")
        if not 5 <= self.batch_timeout_minutes <= 1440:
            raise StampAppError("batch_timeout_minutes 必须在 5 到 1440 之间。")
        if not 10 <= self.queue_size <= 5000:
            raise StampAppError("queue_size 必须在 10 到 5000 之间。")

    def sender_allowed(self, open_id: str) -> bool:
        return self.allow_all_senders or open_id in self.allowed_open_ids

    def chat_allowed(self, chat_id: str) -> bool:
        return not self.allowed_chat_ids or chat_id in self.allowed_chat_ids
