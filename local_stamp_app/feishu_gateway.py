from __future__ import annotations

import hashlib
import json
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

from .engine import StampAppError


FEISHU_BASE_URL = "https://open.feishu.cn/open-apis"


def _load_requests() -> Any:
    try:
        import requests
    except ImportError as exc:
        raise StampAppError(
            "缺少飞书服务网络依赖。请运行 install_feishu_sdk.ps1 后再启动。"
        ) from exc
    return requests


class TenantTokenProvider:
    def __init__(self, app_id: str, app_secret: str, session: Any):
        self.app_id = app_id
        self.app_secret = app_secret
        self.session = session
        self._token = ""
        self._expires_at = 0.0
        self._lock = threading.Lock()

    def get(self) -> str:
        with self._lock:
            if self._token and time.time() < self._expires_at:
                return self._token
            response = self.session.post(
                f"{FEISHU_BASE_URL}/auth/v3/tenant_access_token/internal",
                json={"app_id": self.app_id, "app_secret": self.app_secret},
                timeout=30,
            )
            payload = _json_response("获取 tenant_access_token", response)
            token = str(payload.get("tenant_access_token", ""))
            if not token:
                raise StampAppError("飞书未返回 tenant_access_token。")
            expires = int(payload.get("expire", 7200))
            self._token = token
            self._expires_at = time.time() + max(60, expires - 120)
            return token


class LarkFeishuGateway:
    """Official Feishu OpenAPI calls used by the local stamping service."""

    def __init__(self, app_id: str, app_secret: str):
        requests = _load_requests()
        self.session = requests.Session()
        self.tokens = TenantTokenProvider(app_id, app_secret, self.session)

    def download_resource(self, message_id: str, file_key: str, destination: Path) -> None:
        response = self.session.get(
            f"{FEISHU_BASE_URL}/im/v1/messages/{quote(message_id, safe='')}/resources/{quote(file_key, safe='')}",
            params={"type": "file"},
            headers=self._headers(),
            timeout=(30, 180),
            stream=True,
        )
        if not response.ok:
            _raise_http_error("下载文件", response)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("wb") as output:
            shutil.copyfileobj(response.raw, output)

    def reply_text(self, message_id: str, text: str) -> None:
        self._reply(message_id, "text", {"text": text})

    def upload_file(self, path: Path) -> str:
        with path.open("rb") as stream:
            response = self.session.post(
                f"{FEISHU_BASE_URL}/im/v1/files",
                headers=self._headers(),
                data={"file_type": "pdf", "file_name": path.name},
                files={"file": (path.name, stream, "application/pdf")},
                timeout=(30, 180),
            )
        payload = _json_response("上传文件", response)
        file_key = str((payload.get("data") or {}).get("file_key", ""))
        if not file_key:
            raise StampAppError("飞书上传成功但未返回 file_key。")
        return file_key

    def reply_file(self, message_id: str, file_key: str) -> None:
        self._reply(message_id, "file", {"file_key": file_key})

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.tokens.get()}"}

    def _reply(self, message_id: str, message_type: str, content: dict[str, str]) -> None:
        content_json = json.dumps(content, ensure_ascii=False)
        uuid_value = hashlib.sha256(
            f"{message_id}:{message_type}:{content_json}".encode("utf-8")
        ).hexdigest()[:50]
        response = self.session.post(
            f"{FEISHU_BASE_URL}/im/v1/messages/{quote(message_id, safe='')}/reply",
            headers={**self._headers(), "Content-Type": "application/json"},
            json={
                "content": content_json,
                "msg_type": message_type,
                "reply_in_thread": False,
                "uuid": uuid_value,
            },
            timeout=30,
        )
        _json_response("回复消息", response)


class LightweightMessageEventHandler:
    """Fast long-connection dispatcher for only im.message.receive_v1."""

    def __init__(self, callback: Callable[[dict[str, Any]], None]):
        self.callback = callback

    def _do_without_validation(self, payload: bytes) -> None:
        try:
            data = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise StampAppError(f"无法解析飞书长连接事件：{exc}") from exc
        event_type = str((data.get("header") or {}).get("event_type", ""))
        if event_type == "im.message.receive_v1":
            self.callback(data)


def start_long_connection(
    app_id: str,
    app_secret: str,
    callback: Callable[[dict[str, Any]], None],
) -> None:
    try:
        from lark_oapi.core.enum import LogLevel
        from lark_oapi.ws.client import Client
    except ImportError as exc:
        raise StampAppError(
            "缺少飞书官方长连接 SDK。请运行 install_feishu_sdk.ps1 后再启动。"
        ) from exc
    client = Client(
        app_id,
        app_secret,
        # INFO logs include the full WebSocket URL and its temporary ticket.
        # Keep SDK diagnostics at WARNING while application events stay at INFO.
        log_level=LogLevel.WARNING,
        event_handler=LightweightMessageEventHandler(callback),
    )
    client.start()


def _json_response(operation: str, response: Any) -> dict[str, Any]:
    try:
        payload = response.json()
    except Exception as exc:
        raise StampAppError(
            f"飞书{operation}失败：HTTP {response.status_code}，响应不是 JSON。"
        ) from exc
    if not response.ok or int(payload.get("code", 0)) != 0:
        code = payload.get("code", response.status_code)
        message = payload.get("msg", response.reason)
        raise StampAppError(f"飞书{operation}失败：code={code}，msg={message}")
    return payload


def _raise_http_error(operation: str, response: Any) -> None:
    content_type = str(response.headers.get("Content-Type", ""))
    if "json" in content_type.lower():
        _json_response(operation, response)
    raise StampAppError(f"飞书{operation}失败：HTTP {response.status_code}。")
