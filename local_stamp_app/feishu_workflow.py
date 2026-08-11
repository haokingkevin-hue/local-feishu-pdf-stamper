from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from .engine import StampAppError, StampEngine, sha256_file
from .feishu_config import FeishuSettings
from .feishu_store import FeishuStore, StoredBatch, StoredFile


LOGGER = logging.getLogger(__name__)
INVALID_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass(frozen=True)
class IncomingMessage:
    message_id: str
    chat_id: str
    sender_open_id: str
    message_type: str
    content: dict[str, Any]
    chat_type: str = ""


class FeishuGateway(Protocol):
    def download_resource(self, message_id: str, file_key: str, destination: Path) -> None:
        ...

    def reply_text(self, message_id: str, text: str) -> None:
        ...

    def upload_file(self, path: Path) -> str:
        ...

    def reply_file(self, message_id: str, file_key: str) -> None:
        ...


class FeishuStampWorkflow:
    def __init__(
        self,
        app_dir: Path,
        settings: FeishuSettings,
        engine: StampEngine,
        store: FeishuStore,
        gateway: FeishuGateway,
    ):
        self.app_dir = app_dir.resolve()
        self.settings = settings
        self.engine = engine
        self.store = store
        self.gateway = gateway
        self.inbox_dir = self.app_dir / "data" / "feishu" / "inbox"
        self.output_dir = self.app_dir / "data" / "feishu" / "output"

    def handle(self, message: IncomingMessage) -> None:
        if self.store.is_processed(message.message_id):
            LOGGER.info("忽略重复消息 %s", message.message_id)
            return

        try:
            self.store.expire_batches(self.settings.batch_timeout_minutes)
            if not self.settings.sender_allowed(message.sender_open_id):
                self.gateway.reply_text(
                    message.message_id,
                    "你不在盖章服务白名单中。请管理员将下面的 open_id 加入 "
                    f"config/feishu.json：\n{message.sender_open_id}",
                )
                return
            if not self.settings.chat_allowed(message.chat_id):
                self.gateway.reply_text(message.message_id, "当前会话未获准使用盖章服务。")
                return

            if message.message_type == "file":
                self._handle_file(message)
            elif message.message_type == "text":
                self._handle_text(message)
            else:
                self.gateway.reply_text(
                    message.message_id,
                    "目前只接收 PDF 文件和文字命令。发送“盖章帮助”查看使用方法。",
                )
        except Exception as exc:
            LOGGER.exception("处理飞书消息失败：%s", message.message_id)
            text = str(exc) if isinstance(exc, StampAppError) else "内部处理失败，请查看服务日志。"
            try:
                self.gateway.reply_text(message.message_id, f"处理失败：{text}")
            except Exception:
                LOGGER.exception("发送错误提示失败")
        finally:
            self.store.mark_processed(message.message_id)

    def _handle_text(self, message: IncomingMessage) -> None:
        command = str(message.content.get("text", "")).strip()
        # Group @ messages represent mentions as @_user_1, @_user_2, ...
        command = re.sub(r"@_user_\d+\s*", "", command).strip()
        commands = self.settings.commands
        if command == commands["start"]:
            batch = self.store.start_batch(message.chat_id, message.sender_open_id)
            self.gateway.reply_text(
                message.message_id,
                f"已开始新的盖章批次 {batch.batch_id[:8]}。请逐个发送 PDF，完成后发送“{commands['submit']}”。",
            )
        elif command == commands["submit"]:
            self._submit(message)
        elif command == commands["confirm"]:
            self._confirm(message)
        elif command == commands["cancel"]:
            self._cancel(message)
        elif command == commands["status"]:
            self._status(message)
        elif command == commands["help"]:
            self.gateway.reply_text(message.message_id, self._help_text())
        else:
            self.gateway.reply_text(
                message.message_id,
                f"未识别命令。发送“{commands['help']}”查看使用方法。",
            )

    def _handle_file(self, message: IncomingMessage) -> None:
        raw_name = str(message.content.get("file_name", ""))
        file_key = str(message.content.get("file_key", "")).strip()
        file_name = self._safe_filename(raw_name)
        if not file_key:
            raise StampAppError("文件消息缺少 file_key。")
        if Path(file_name).suffix.lower() != ".pdf":
            raise StampAppError("目前只处理 PDF 文件。")

        if self.settings.auto_process_on_file:
            batch = self.store.start_batch(message.chat_id, message.sender_open_id)
        else:
            batch = self.store.get_active_batch(message.chat_id, message.sender_open_id)
            if batch is None:
                batch = self.store.start_batch(message.chat_id, message.sender_open_id)
        if batch.state != "collecting":
            raise StampAppError(
                f"当前批次正在等待确认。请发送“{self.settings.commands['confirm']}”或“{self.settings.commands['cancel']}”。"
            )

        files = self.store.list_files(batch.batch_id)
        if len(files) >= self.settings.max_files_per_batch:
            raise StampAppError(f"每批最多 {self.settings.max_files_per_batch} 个文件。")

        batch_dir = self.inbox_dir / batch.batch_id
        batch_dir.mkdir(parents=True, exist_ok=True)
        destination = self._unique_path(batch_dir, file_name)
        self.gateway.download_resource(message.message_id, file_key, destination)
        if not destination.is_file():
            raise StampAppError("飞书文件下载失败。")
        if destination.stat().st_size > self.settings.max_file_mb * 1024 * 1024:
            destination.unlink(missing_ok=True)
            raise StampAppError(f"文件超过 {self.settings.max_file_mb} MB 限制。")

        stored = self.store.add_file(
            batch_id=batch.batch_id,
            source_message_id=message.message_id,
            file_key=file_key,
            original_name=file_name,
            local_path=str(destination),
        )
        try:
            analysis = self.engine.analyze(destination)
            seller = analysis.parties.get("seller")
            buyer = analysis.parties.get("buyer")
            error = "；".join(analysis.warnings)
            status = "ready" if analysis.can_stamp else "rejected"
            self.store.update_file_analysis(
                stored.file_id,
                source_sha256=analysis.source_sha256,
                status=status,
                document_type=analysis.template.document_type,
                seller=seller.name if seller else "",
                buyer=buyer.name if buyer else "",
                error=error,
            )
        except Exception as exc:
            self.store.update_file_analysis(
                stored.file_id,
                source_sha256=sha256_file(destination),
                status="rejected",
                error=str(exc),
            )
            raise
        if analysis.can_stamp:
            if self.settings.auto_process_on_file:
                self.gateway.reply_text(
                    message.message_id,
                    f"识别成功，正在盖章：{file_name}\n"
                    f"类型：{analysis.template.display_name}\n"
                    f"卖方：{seller.name if seller else '未识别'}\n"
                    f"买方：{buyer.name if buyer else '未识别'}",
                )
                self._execute(batch, message.message_id)
            else:
                self.gateway.reply_text(
                    message.message_id,
                    f"已加入批次 {batch.batch_id[:8]}：{file_name}\n"
                    f"类型：{analysis.template.display_name}\n"
                    f"卖方：{seller.name if seller else '未识别'}\n"
                    f"买方：{buyer.name if buyer else '未识别'}",
                )
        else:
            self.gateway.reply_text(message.message_id, f"文件未通过安全检查：{error}")

    def _submit(self, message: IncomingMessage) -> None:
        batch = self._require_active(message)
        if batch.state == "awaiting_confirmation":
            self.gateway.reply_text(message.message_id, self._batch_summary(batch, confirmation=True))
            return
        files = self.store.list_files(batch.batch_id)
        if not files:
            raise StampAppError("当前批次没有文件。")
        not_ready = [item for item in files if item.status != "ready"]
        if not_ready:
            names = "、".join(item.original_name for item in not_ready)
            raise StampAppError(f"以下文件未通过检查，不能提交：{names}")
        if self.settings.require_confirmation:
            self.store.set_batch_state(
                batch.batch_id, "awaiting_confirmation", message.message_id
            )
            batch = self.store.get_batch(batch.batch_id)
            self.gateway.reply_text(message.message_id, self._batch_summary(batch, confirmation=True))
        else:
            self._execute(batch, message.message_id)

    def _confirm(self, message: IncomingMessage) -> None:
        batch = self._require_active(message)
        if batch.state != "awaiting_confirmation":
            raise StampAppError(f"请先发送“{self.settings.commands['submit']}”检查批次。")
        self._execute(batch, message.message_id)

    def _cancel(self, message: IncomingMessage) -> None:
        batch = self._require_active(message)
        self.store.set_batch_state(batch.batch_id, "cancelled")
        self.gateway.reply_text(message.message_id, f"已取消批次 {batch.batch_id[:8]}，原始文件仍保留在审计目录。")

    def _status(self, message: IncomingMessage) -> None:
        batch = self.store.get_active_batch(message.chat_id, message.sender_open_id)
        if batch is None:
            self.gateway.reply_text(message.message_id, "当前没有进行中的盖章批次。")
            return
        self.gateway.reply_text(message.message_id, self._batch_summary(batch, confirmation=False))

    def _execute(self, batch: StoredBatch, reply_to_message_id: str) -> None:
        files = self.store.list_files(batch.batch_id)
        if not files or any(item.status != "ready" for item in files):
            raise StampAppError("批次状态已变化，请重新提交检查。")
        self.store.set_batch_state(batch.batch_id, "processing")
        success_count = 0
        errors: list[str] = []
        batch_output = self.output_dir / batch.batch_id
        batch_output.mkdir(parents=True, exist_ok=True)

        for item in files:
            try:
                source = Path(item.local_path)
                if not source.is_file():
                    raise StampAppError("本地原始文件不存在。")
                if sha256_file(source) != item.source_sha256:
                    raise StampAppError("原始文件哈希已变化，已拒绝盖章。")
                analysis = self.engine.analyze(source)
                if not analysis.can_stamp:
                    raise StampAppError("；".join(analysis.warnings))
                if analysis.source_sha256 != item.source_sha256:
                    raise StampAppError("复核时原始文件哈希不一致。")
                output_name = f"{Path(item.original_name).stem}_已盖章.pdf"
                output_path = self._unique_path(batch_output, output_name)
                self.engine.export(analysis, output_path)
                if output_path.stat().st_size > self.settings.max_output_mb * 1024 * 1024:
                    raise StampAppError(f"输出文件超过飞书 {self.settings.max_output_mb} MB 限制。")
                output_file_key = self.gateway.upload_file(output_path)
                self.gateway.reply_file(reply_to_message_id, output_file_key)
                self.store.update_file_result(
                    item.file_id, status="sent", output_path=str(output_path)
                )
                success_count += 1
            except Exception as exc:
                LOGGER.exception("批次 %s 文件 %s 处理失败", batch.batch_id, item.original_name)
                self.store.update_file_result(item.file_id, status="failed", error=str(exc))
                errors.append(f"{item.original_name}：{exc}")

        final_state = "completed" if not errors else "completed_with_errors"
        self.store.set_batch_state(batch.batch_id, final_state)
        text = f"批次 {batch.batch_id[:8]} 已完成：成功 {success_count}，失败 {len(errors)}。"
        if errors:
            text += "\n" + "\n".join(errors)
        self.gateway.reply_text(reply_to_message_id, text)

    def _require_active(self, message: IncomingMessage) -> StoredBatch:
        batch = self.store.get_active_batch(message.chat_id, message.sender_open_id)
        if batch is None:
            raise StampAppError(f"没有进行中的批次。请发送“{self.settings.commands['start']}”。")
        return batch

    def _batch_summary(self, batch: StoredBatch, *, confirmation: bool) -> str:
        files = self.store.list_files(batch.batch_id)
        state_names = {
            "collecting": "收集中",
            "awaiting_confirmation": "等待确认",
            "processing": "处理中",
        }
        lines = [
            f"批次 {batch.batch_id[:8]}（{state_names.get(batch.state, batch.state)}），共 {len(files)} 个文件："
        ]
        for index, item in enumerate(files, start=1):
            type_name = {"contract": "合同", "invoice": "发票"}.get(
                item.document_type, item.document_type or "未知"
            )
            lines.append(
                f"{index}. {item.original_name}｜{type_name}｜卖方 {item.seller or '未识别'}｜买方 {item.buyer or '未识别'}｜{item.status}"
            )
        if confirmation:
            lines.append(
                f"请核对以上公司和文件类型。确认无误后发送“{self.settings.commands['confirm']}”；有误请发送“{self.settings.commands['cancel']}”。"
            )
        return "\n".join(lines)

    def _help_text(self) -> str:
        commands = self.settings.commands
        if self.settings.auto_process_on_file:
            return (
                "直接发送未盖章的固定模板合同或发票 PDF 即可。\n"
                "机器人会自动识别文件类型和公司、公章校验、盖章并回传结果。\n"
                f"查询异常批次：{commands['status']}。"
            )
        return (
            "飞书自动盖章使用方法：\n"
            f"1. 发送“{commands['start']}”新建批次。\n"
            "2. 逐个发送合同或发票 PDF（也可直接发第一个 PDF 自动建批次）。\n"
            f"3. 发送“{commands['submit']}”查看识别结果。\n"
            f"4. 核对无误后发送“{commands['confirm']}”。\n"
            f"查询进度：{commands['status']}；取消：{commands['cancel']}。"
        )

    @staticmethod
    def _safe_filename(value: str) -> str:
        name = Path(value).name.strip()
        name = INVALID_FILENAME.sub("_", name).rstrip(". ")
        if not name:
            name = "未命名文件.pdf"
        return name[:180]

    @staticmethod
    def _unique_path(directory: Path, file_name: str) -> Path:
        destination = directory / file_name
        counter = 2
        while destination.exists():
            destination = directory / f"{Path(file_name).stem}_{counter}{Path(file_name).suffix}"
            counter += 1
        return destination


def parse_event_content(raw_content: str) -> dict[str, Any]:
    try:
        content = json.loads(raw_content or "{}")
    except json.JSONDecodeError as exc:
        raise StampAppError(f"无法解析飞书消息内容：{exc}") from exc
    if not isinstance(content, dict):
        raise StampAppError("飞书消息内容格式不正确。")
    return content
