"""Finite hostile-peer framing and native acknowledgement oracles."""
import base64
import hashlib
import json
import struct
import unittest
from unittest.mock import patch

from wb_python import WorkbenchError, build_request
from wb_python._native import NativeClient
from wb_python._websocket import GUID, MAX_MESSAGE, UnixWebSocket


class ByteSocket:
    def __init__(self, incoming=b""):
        self.incoming = bytearray(incoming)
        self.sent = bytearray()

    def recv(self, maximum):
        data = bytes(self.incoming[:maximum])
        del self.incoming[:maximum]
        return data

    def sendall(self, data):
        self.sent.extend(data)

    def close(self):
        pass

    def settimeout(self, value):
        pass


def websocket(data=b""):
    ws = UnixWebSocket.__new__(UnixWebSocket)
    ws._socket = ByteSocket(data)
    ws._buffer = bytearray()
    ws._closed = False
    return ws


def frame(opcode, data=b"", *, fin=True):
    return bytes([(128 if fin else 0) | opcode, len(data)]) + data


class ScriptPeer:
    def __init__(self, behavior=None, *, user_agent="codex-tui/0.171.0 (Synthetic)"):
        self.calls = []
        self.pending = []
        self.behavior = behavior
        self.user_agent = user_agent
        self.closed = False

    def send_text(self, raw):
        value = json.loads(raw)
        self.calls.append(value)
        if value["method"] == "initialize":
            self.pending.append(json.dumps({"id": value["id"], "result": {"userAgent": self.user_agent}}))
        elif value["method"] != "initialized":
            if self.behavior:
                self.pending.extend(self.behavior(value))
            else:
                self.pending.append(json.dumps({"id": value["id"], "result": {}}))

    def recv_text(self):
        if not self.pending:
            raise TimeoutError("synthetic lost acknowledgement")
        return self.pending.pop(0)

    def close(self):
        self.closed = True


class Transport(unittest.TestCase):
    def refusal(self, code, operation):
        with self.assertRaises(WorkbenchError) as caught:
            operation()
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_case_sensitive_accept_header_and_leftover_first_frame(self):
        nonce = base64.b64encode(b"x" * 16).decode()
        accept = base64.b64encode(hashlib.sha1((nonce + GUID).encode()).digest()).decode()
        header = ("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: keep-alive, Upgrade\r\n"
                  "Sec-WebSocket-Accept: " + accept + "\r\n\r\n").encode()
        ws = websocket(header + frame(1, b"ok"))
        with patch("wb_python._websocket.os.urandom", return_value=b"x" * 16):
            ws._handshake()
        self.assertEqual(ws.recv_text(), "ok")
        wrong = websocket(header.replace(accept.encode(), accept.lower().encode()))
        with patch("wb_python._websocket.os.urandom", return_value=b"x" * 16):
            self.refusal("invalid_handshake", wrong._handshake)

    def test_initialize_admits_only_selected_versions_and_advertises_current_app(self):
        for version in ("0.171.0", "0.172.0", "0.175.0", "0.179.0", "0.180.0"):
            for suffix in ("", " (Synthetic; owned peer)"):
                with self.subTest(version=version, suffix=suffix):
                    peer = ScriptPeer(user_agent="codex-tui/" + version + suffix)
                    native = NativeClient(None, _transport=peer)
                    self.assertEqual([row["method"] for row in peer.calls], ["initialize", "initialized"])
                    self.assertEqual(peer.calls[0]["params"], {
                        "clientInfo": {"name": "wb-python", "version": "0.2.1"},
                        "capabilities": {"experimentalApi": True}})
                    self.assertFalse(peer.closed)
                    native.close()
                    self.assertTrue(peer.closed)
        direct = ScriptPeer(user_agent="wb-python/0.175.0 (Synthetic)")
        native = NativeClient(None, _transport=direct)
        self.assertEqual(native.version, "0.175.0")
        self.assertEqual([row["method"] for row in direct.calls], ["initialize", "initialized"])
        native.close()

    def test_ordinary_native_qualification_keeps_protected_adapters_independent(self):
        from wb_python._managed_native import ManagedNative
        from wb_python._visit_native import VisitNative

        self.assertEqual(ManagedNative.versions, {"0.172.0", "0.173.0", "0.175.0"})
        self.assertEqual(VisitNative.versions, {"0.175.0"})

    def test_unknown_malformed_and_future_versions_close_before_native_operations(self):
        agents = [None, 172, {}, "", "codex-tui/0.167.0", "codex-tui/0.171.1", "codex-tui/0.172.1",
                  "codex-tui/0.173.0", "codex-tui/1.172.0", "codex-tui/0.172.00",
                  "codex-tui/0.172.0-dev", "codex-tui/0.172.0.1", "codex-tui/0.172",
                  "other-client/0.172.0", "prefix codex-tui/0.172.0", "xcodex-tui/0.171.0",
                  "wb-python/0.172.0", "wb-python/0.175.0-dev", "wb-python/0.176.0",
                  "other-client/0.175.0", "codex-tui/0.179.1", "codex-tui/0.180.1",
                  "codex-tui/0.179.0-rc.1", "codex-tui/0.180.0+build", "codex-tui/0.181.0",
                  "wb-python/0.179.0", "wb-python/0.180.0", "other-client/0.180.0"]
        for agent in agents:
            with self.subTest(agent=agent):
                peer = ScriptPeer(user_agent=agent)
                error = self.refusal("unsupported_native_version", lambda: NativeClient(None, _transport=peer))
                self.assertFalse(error.acceptance_unknown)
                self.assertTrue(peer.closed)
                self.assertEqual([row["method"] for row in peer.calls], ["initialize"])

    def test_client_frames_are_masked_and_roundtrip_payload(self):
        for size in (1, 126, 65536):
            ws = websocket()
            value = "x" * size
            ws.send_text(value)
            raw = bytes(ws._socket.sent)
            self.assertEqual(raw[0], 0x81)
            self.assertTrue(raw[1] & 128)
            offset = 2 if size < 126 else 4 if size <= 65535 else 10
            mask, payload = raw[offset:offset + 4], raw[offset + 4:]
            self.assertEqual(bytes(v ^ mask[i % 4] for i, v in enumerate(payload)).decode(), value)

    def test_fragmented_utf8_with_interleaved_ping_and_pong(self):
        raw = "가".encode()
        ws = websocket(frame(1, raw[:1], fin=False) + frame(9, b"p") + frame(0, raw[1:]))
        self.assertEqual(ws.recv_text(), "가")
        self.assertEqual(ws._socket.sent[0], 0x8A)

    def test_invalid_frames_close_and_size_bounds_fail_before_payload_read(self):
        cases = [
            (b"\xc1\x00", "invalid_frame"), (b"\x81\x80", "invalid_frame"),
            (frame(0, b"x"), "invalid_frame"), (frame(2, b"x"), "invalid_frame"),
            (frame(9, b"x", fin=False), "invalid_frame"), (frame(1, b"\xff"), "invalid_frame"),
            (b"\x81\x7e\x00\x01", "invalid_frame"),
            (b"\x81\x7f" + struct.pack("!Q", MAX_MESSAGE + 1), "message_too_large"),
            (frame(8, b"x"), "invalid_frame"), (frame(8, struct.pack("!H", 1000)), "connection_closed"),
        ]
        for raw, code in cases:
            with self.subTest(raw=raw[:10]):
                self.refusal(code, websocket(raw).recv_text)

    def test_missing_or_wrong_rpc_ack_is_unknown_without_retry(self):
        for behavior in (lambda _: [], lambda value: [json.dumps({"id": value["id"] + 1, "result": {}})],
                         lambda _: ["not json"]):
            peer = ScriptPeer(behavior)
            native = NativeClient(None, _transport=peer)
            error = self.refusal("acceptance_unknown", lambda: native.submit("thread", "correlation", build_request({"message": "selected"})))
            self.assertTrue(error.acceptance_unknown)
            self.assertEqual(sum(row["method"] == "thread/queue/add" for row in peer.calls), 1)
            self.assertNotIn("approvalPolicy", json.dumps(peer.calls))

    def test_native_rejection_and_approval_are_never_autoapproved(self):
        peer = ScriptPeer(lambda value: [json.dumps({"id": value["id"], "error": {"code": -1, "message": "private details"}})])
        native = NativeClient(None, _transport=peer)
        error = self.refusal("native_rejected", lambda: native.start("t", "q"))
        self.assertNotIn("private details", json.dumps(error.as_dict()))
        approval = ScriptPeer(lambda _: [json.dumps({"id": "review-1", "method": "item/commandExecution/requestApproval", "params": {}})])
        native = NativeClient(None, _transport=approval)
        self.refusal("acceptance_unknown", lambda: native.start("t", "q"))
        self.assertEqual([r["method"] for r in approval.calls], ["initialize", "initialized", "thread/queue/start"])

    def test_resume_sends_only_exact_identity_and_metadata_only_flag(self):
        peer = ScriptPeer(lambda value: [json.dumps({"id": value["id"], "result": {"thread": {"id": "exact"}}})])
        native = NativeClient(None, _transport=peer)
        self.assertEqual(native.resume("exact")["id"], "exact")
        self.assertEqual(peer.calls[-1]["params"], {"threadId": "exact", "excludeTurns": True})

    def test_native_event_buffer_projects_metadata_without_tool_or_turn_bodies(self):
        sentinel = "private tool body" * 10000
        def response(value):
            return [json.dumps({"method": "turn/completed", "params": {"threadId": "t", "turn": {"id": "turn", "items": [sentinel]}}}),
                    json.dumps({"id": value["id"], "result": {"thread": {"id": "t"}}})]
        peer = ScriptPeer(response)
        native = NativeClient(None, _transport=peer)
        native.read_thread("t")
        events = native.notifications()
        self.assertEqual(events, [{"method": "turn/completed", "params": {"threadId": "t", "turnId": "turn"}}])
        self.assertNotIn("private tool body", json.dumps(events))

    def test_correlation_scan_is_one_selected_thread_items_pagination_route(self):
        peer = ScriptPeer(lambda value: [json.dumps({"id": value["id"], "result": {"data": [], "nextCursor": None}})])
        native = NativeClient(None, _transport=peer)
        native.items("selected-thread", None)
        self.assertEqual(peer.calls[-1]["method"], "thread/items/list")
        self.assertEqual(peer.calls[-1]["params"], {"threadId": "selected-thread", "limit": 100,
                                                  "cursor": None, "sortDirection": "desc"})


if __name__ == "__main__":
    unittest.main()
