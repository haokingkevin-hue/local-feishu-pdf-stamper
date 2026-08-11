from __future__ import annotations

import logging
import queue
import threading
from pathlib import Path
from typing import Any

from .engine import StampAppError, StampEngine
from .feishu_config import FeishuSettings
from .feishu_gateway import LarkFeishuGateway, start_long_connection
from .feishu_store import FeishuStore
from .feishu_workflow import FeishuStampWorkflow, IncomingMessage, parse_event_content


LOGGER = logging.getLogger(__name__)


class FeishuStampService:
    def __init__(self, app_dir: Path, settings: FeishuSettings):
        self.app_dir = app_dir.resolve()
        self.settings = settings
        self.messages: queue.Queue[IncomingMessage] = queue.Queue(
            maxsize=settings.queue_size
        )
        self.gateway = LarkFeishuGateway(settings.app_id, settings.app_secret)
        self.workflow = FeishuStampWorkflow(
            self.app_dir,
            settings,
            StampEngine(self.app_dir),
            FeishuStore(self.app_dir / "data" / "feishu" / "jobs.db"),
            self.gateway,
        )

    def start(self) -> None:
        worker = threading.Thread(
            target=self._worker_loop, name="feishu-stamp-worker", daemon=True
        )
        worker.start()
        LOGGER.info("盖章工作线程已启动，正在连接飞书……")
        start_long_connection(
            self.settings.app_id, self.settings.app_secret, self._on_message_event
        )

    def _on_message_event(self, payload: dict[str, Any]) -> None:
        try:
            event = payload.get("event") or {}
            sender = ((event.get("sender") or {}).get("sender_id") or {})
            source = event.get("message") or {}
            message = IncomingMessage(
                message_id=str(source.get("message_id", "")),
                chat_id=str(source.get("chat_id", "")),
                chat_type=str(source.get("chat_type", "")),
                sender_open_id=str(sender.get("open_id", "")),
                message_type=str(source.get("message_type", "")),
                content=parse_event_content(str(source.get("content", "{}"))),
            )
            if not message.message_id or not message.sender_open_id:
                raise StampAppError("消息事件缺少 message_id 或 sender open_id。")
            self.messages.put_nowait(message)
            LOGGER.info("消息已进入队列：%s %s", message.message_id, message.message_type)
        except queue.Full:
            LOGGER.error("消息队列已满，飞书消息未进入处理队列")
        except Exception:
            LOGGER.exception("无法解析飞书消息事件")

    def _worker_loop(self) -> None:
        while True:
            message = self.messages.get()
            try:
                self.workflow.handle(message)
            except Exception:
                LOGGER.exception("工作线程出现未捕获异常")
            finally:
                self.messages.task_done()


def validate_runtime(app_dir: Path, settings: FeishuSettings) -> None:
    settings.validate(require_credentials=True)
    StampEngine(app_dir)
    FeishuStore(app_dir / "data" / "feishu" / "jobs.db")
    # Check REST dependencies before connecting; the long-connection modules load on start.
    LarkFeishuGateway(settings.app_id, settings.app_secret)
    if not (app_dir / "stamps").is_dir():
        raise StampAppError("缺少 stamps 公章目录。")
