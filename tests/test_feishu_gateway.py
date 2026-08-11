from __future__ import annotations

import json
import unittest

from local_stamp_app.feishu_gateway import LightweightMessageEventHandler


class LightweightEventHandlerTests(unittest.TestCase):
    def test_only_message_receive_event_is_forwarded(self) -> None:
        received: list[dict] = []
        handler = LightweightMessageEventHandler(received.append)
        payload = {
            "schema": "2.0",
            "header": {"event_type": "im.message.receive_v1"},
            "event": {"message": {"message_id": "om_1"}},
        }
        handler._do_without_validation(json.dumps(payload).encode("utf-8"))
        self.assertEqual("om_1", received[0]["event"]["message"]["message_id"])

        ignored = {"header": {"event_type": "contact.user.created_v3"}}
        handler._do_without_validation(json.dumps(ignored).encode("utf-8"))
        self.assertEqual(1, len(received))

    def test_official_websocket_client_imports(self) -> None:
        from lark_oapi.ws.client import Client

        self.assertTrue(callable(Client))


if __name__ == "__main__":
    unittest.main()
