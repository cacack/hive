# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
import asyncio
import contextlib
import io
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "builder"))

import credential_proxy as cp  # noqa: E402

REAL = "real-token-for-the-test"
BODY = b'{"model":"m","max_tokens":1}'


def head(method="POST", path="/v1/messages", headers=(), length=len(BODY)):
    lines = [f"{method} {path} HTTP/1.1", "Host: anthropic:8081",
             *headers]
    if length is not None:
        lines.append(f"Content-Length: {length}")
    return ("\r\n".join(lines) + "\r\n\r\n").encode()


class Parse(unittest.TestCase):
    def assertRefused(self, status, **kwargs):
        with self.assertRaises(cp.Refused) as caught:
            cp.parse(head(**kwargs))
        self.assertTrue(caught.exception.status.startswith(status))

    def test_messages_paths_pass(self):
        for path in ("/v1/messages", "/v1/messages?beta=true",
                     "/v1/messages/count_tokens"):
            with self.subTest(path=path):
                self.assertEqual(cp.parse(head(path=path))[0], path)

    def test_other_paths_and_methods_are_refused(self):
        for kwargs in ({"path": "/v1/files"}, {"path": "/v1/models"},
                       {"path": "/v1/messages/batches"},
                       {"path": "/v1/messagesx"}, {"path": "/v1/messages/../files"},
                       {"path": "https://example.com/v1/messages"},
                       {"method": "GET"}, {"method": "CONNECT", "path": "example.com:443"}):
            with self.subTest(**kwargs):
                self.assertRefused("403", **kwargs)

    def test_a_body_needs_a_plain_length(self):
        self.assertRefused("411", length=None)
        self.assertRefused("411", headers=["Transfer-Encoding: chunked"])
        self.assertRefused("413", length=cp.MAX_BODY + 1)

    def test_a_bare_line_break_in_a_header_is_refused(self):
        self.assertRefused("400", headers=["x-test: a\nAuthorization: Bearer theirs"])
        self.assertRefused("400", headers=["x-test: a\rb"])

    def test_the_log_line_drops_the_query(self):
        self.assertEqual(cp.parse(head(path="/v1/messages?x=secret"))[3],
                         "POST /v1/messages")


class UpstreamHead(unittest.TestCase):
    def build(self, headers):
        path, parsed, length, _ = cp.parse(head(headers=headers))
        return cp.upstream_head(path, parsed, length, REAL).decode().split("\r\n")

    def test_the_sessions_credentials_are_replaced(self):
        lines = self.build(["x-api-key: theirs", "Authorization: Bearer theirs",
                            "X-API-KEY: theirs-too", "Proxy-Authorization: theirs"])
        self.assertNotIn("theirs", "\n".join(lines))
        self.assertEqual([l for l in lines if l.lower().startswith("authorization:")],
                         [f"Authorization: Bearer {REAL}"])
        self.assertEqual([l for l in lines if l.lower().startswith("x-api-key")], [])

    def test_host_and_connection_are_the_proxys(self):
        lines = self.build(["Connection: keep-alive"])
        self.assertIn("Host: api.anthropic.com", lines)
        self.assertEqual([l for l in lines if l.lower().startswith(("host:", "connection:"))],
                         ["Host: api.anthropic.com", "Connection: close"])

    def test_other_headers_pass(self):
        lines = self.build(["anthropic-version: 2023-06-01", "anthropic-beta: a,b",
                            "content-type: application/json"])
        for wanted in ("anthropic-version: 2023-06-01", "anthropic-beta: a,b",
                       "content-type: application/json"):
            self.assertIn(wanted, lines)


class Handle(unittest.IsolatedAsyncioTestCase):
    """The whole path, against a fake upstream on a local socket."""

    async def asyncSetUp(self):
        self.seen = []
        self.reply = (b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n"
                      b"Connection: close\r\n\r\ndata: one\n\ndata: two\n\n")

        async def upstream(reader, writer):
            got = await reader.readuntil(b"\r\n\r\n")
            got += await reader.readexactly(len(BODY))
            self.seen.append(got)
            writer.write(self.reply)
            await writer.drain()
            writer.close()

        self.upstream = await asyncio.start_server(upstream, "127.0.0.1", 0)
        up_port = self.upstream.sockets[0].getsockname()[1]
        self.tmp = tempfile.TemporaryDirectory()
        self.token_file = pathlib.Path(self.tmp.name, "token")
        self.token_file.write_text(REAL + "\n")
        self.proxy = await asyncio.start_server(
            lambda r, w: cp.handle(
                r, w, str(self.token_file),
                lambda: asyncio.open_connection("127.0.0.1", up_port)),
            "127.0.0.1", 0)
        self.port = self.proxy.sockets[0].getsockname()[1]

    async def asyncTearDown(self):
        for server in (self.proxy, self.upstream):
            server.close()
            await server.wait_closed()
        self.tmp.cleanup()

    async def send(self, raw):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
            writer.write(raw)
            await writer.drain()
            response = await reader.read()
            writer.close()
            await asyncio.sleep(0)
        return response, printed.getvalue()

    async def test_a_messages_call_goes_up_with_the_real_token(self):
        response, log = await self.send(
            head(headers=["x-api-key: placeholder"]) + BODY)
        self.assertEqual(response, self.reply)
        sent = self.seen[0].decode()
        self.assertIn(f"Authorization: Bearer {REAL}\r\n", sent)
        self.assertNotIn("placeholder", sent)
        self.assertTrue(sent.endswith(BODY.decode()))
        self.assertIn("forwarded: POST /v1/messages -> HTTP/1.1 200 OK", log)
        self.assertNotIn(REAL, log)

    async def test_the_token_is_read_for_each_request(self):
        await self.send(head() + BODY)
        self.token_file.write_text("refreshed-token")
        await self.send(head() + BODY)
        self.assertIn("Bearer refreshed-token\r\n", self.seen[1].decode())

    async def test_a_refused_path_never_reaches_the_upstream(self):
        response, log = await self.send(head(path="/v1/files") + BODY)
        self.assertTrue(response.startswith(b"HTTP/1.1 403"))
        self.assertEqual(self.seen, [])
        self.assertIn("refused: POST /v1/files", log)

    async def test_no_token_file_is_a_502(self):
        self.token_file.unlink()
        response, _ = await self.send(head() + BODY)
        self.assertTrue(response.startswith(b"HTTP/1.1 502"))
        self.assertEqual(self.seen, [])


if __name__ == "__main__":
    unittest.main()
