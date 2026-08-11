from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from local_stamp_app.engine import StampEngine
from local_stamp_app.feishu_config import DEFAULT_COMMANDS, FeishuSettings
from local_stamp_app.feishu_store import FeishuStore
from local_stamp_app.feishu_workflow import FeishuStampWorkflow, IncomingMessage
from tests.fixtures import create_fixture_app, make_pdf


class FakeGateway:
    def __init__(self, resources: dict[str, Path]):
        self.resources = resources
        self.text_replies: list[tuple[str, str]] = []
        self.file_replies: list[tuple[str, str]] = []
        self.uploaded: list[Path] = []

    def download_resource(self, message_id: str, file_key: str, destination: Path) -> None:
        shutil.copy2(self.resources[file_key], destination)

    def reply_text(self, message_id: str, text: str) -> None:
        self.text_replies.append((message_id, text))

    def upload_file(self, path: Path) -> str:
        self.uploaded.append(path)
        return f"uploaded-{len(self.uploaded)}"

    def reply_file(self, message_id: str, file_key: str) -> None:
        self.file_replies.append((message_id, file_key))


class FeishuWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.app_dir = Path(self.temp.name)
        create_fixture_app(self.app_dir)
        self.contract = self.app_dir / "contract.pdf"
        self.invoice = self.app_dir / "invoice.pdf"
        make_pdf(self.contract, "contract")
        make_pdf(self.invoice, "invoice")
        self.settings = FeishuSettings(
            app_id="cli_test",
            app_secret="test-only-secret",
            allow_all_senders=True,
            commands=dict(DEFAULT_COMMANDS),
        )
        self.gateway = FakeGateway({"contract": self.contract, "invoice": self.invoice})
        self.store = FeishuStore(self.app_dir / "data" / "feishu" / "jobs.db")
        self.workflow = FeishuStampWorkflow(
            self.app_dir,
            self.settings,
            StampEngine(self.app_dir),
            self.store,
            self.gateway,
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def message(self, number: int, message_type: str, content: dict[str, str]) -> IncomingMessage:
        return IncomingMessage(
            message_id=f"m{number}",
            chat_id="chat1",
            sender_open_id="ou_test_user",
            message_type=message_type,
            content=content,
        )

    def test_two_file_batch_requires_confirmation_and_returns_both(self) -> None:
        self.workflow.handle(self.message(1, "text", {"text": "开始盖章"}))
        self.workflow.handle(
            self.message(2, "file", {"file_key": "contract", "file_name": "合同.pdf"})
        )
        self.workflow.handle(
            self.message(3, "file", {"file_key": "invoice", "file_name": "发票.pdf"})
        )
        self.workflow.handle(self.message(4, "text", {"text": "提交盖章"}))
        self.assertIn("请核对", self.gateway.text_replies[-1][1])
        self.workflow.handle(self.message(5, "text", {"text": "确认盖章"}))
        self.assertEqual(2, len(self.gateway.uploaded))
        self.assertEqual(2, len(self.gateway.file_replies))
        self.assertTrue(all(path.is_file() for path in self.gateway.uploaded))
        self.assertIn("成功 2，失败 0", self.gateway.text_replies[-1][1])

    def test_direct_mode_stamps_file_without_commands(self) -> None:
        settings = FeishuSettings(
            app_id="cli_test",
            app_secret="test-only-secret",
            allow_all_senders=True,
            auto_process_on_file=True,
            require_confirmation=False,
            commands=dict(DEFAULT_COMMANDS),
        )
        workflow = FeishuStampWorkflow(
            self.app_dir,
            settings,
            StampEngine(self.app_dir),
            self.store,
            self.gateway,
        )
        workflow.handle(
            self.message(9, "file", {"file_key": "contract", "file_name": "合同.pdf"})
        )
        self.assertEqual(1, len(self.gateway.uploaded))
        self.assertEqual([("m9", "uploaded-1")], self.gateway.file_replies)
        self.assertIn("成功 1，失败 0", self.gateway.text_replies[-1][1])

    def test_duplicate_message_is_ignored(self) -> None:
        message = self.message(1, "text", {"text": "开始盖章"})
        self.workflow.handle(message)
        reply_count = len(self.gateway.text_replies)
        self.workflow.handle(message)
        self.assertEqual(reply_count, len(self.gateway.text_replies))

    def test_group_mention_command_is_accepted(self) -> None:
        self.workflow.handle(self.message(7, "text", {"text": "@_user_1 开始盖章"}))
        self.assertIn("已开始新的盖章批次", self.gateway.text_replies[-1][1])

    def test_unauthorized_sender_gets_open_id_hint(self) -> None:
        settings = FeishuSettings(
            app_id="cli_test",
            app_secret="test-only-secret",
            allowed_open_ids=("ou_test_admin",),
        )
        workflow = FeishuStampWorkflow(
            self.app_dir,
            settings,
            StampEngine(self.app_dir),
            self.store,
            self.gateway,
        )
        workflow.handle(self.message(8, "text", {"text": "盖章帮助"}))
        self.assertIn("ou_test_user", self.gateway.text_replies[-1][1])


if __name__ == "__main__":
    unittest.main()
