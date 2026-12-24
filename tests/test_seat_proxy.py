"""The Builder's seat proxy (decision 0033), against a fake Claude API on
loopback."""

import contextlib
import http.client
import http.server
import io
import pathlib
import sys
import threading
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "builder"))

import seat_proxy as sp  # noqa: E402

TOKEN = "real-token"


class FakeApi(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.seen.append((self.path, dict(self.headers.items()), body))
        self.server.answer(self)

    def log_message(self, *args):
        pass


def sized(h):
    h.send_response(429)
    h.send_header("Content-Length", "4")
    h.send_header("retry-after", "7")
    h.send_header("Set-Cookie", "a=b")
    h.end_headers()
    h.wfile.write(b"busy")


def cut_off(h):
    h.send_response(200)
    h.send_header("Transfer-Encoding", "chunked")
    h.end_headers()
    h.wfile.write(b"3\r\none\r\n")
    h.close_connection = True


class SeatProxy(unittest.TestCase):
    def serve(self, handler):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def setUp(self):
        self.log = io.StringIO()
        redirect = contextlib.redirect_stdout(self.log)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)
        self.api = self.serve(FakeApi)
        self.api.seen, self.api.answer = [], sized
        self.proxy = self.serve(sp.make_handler(TOKEN, lambda: self.client(self.api)))

    def client(self, server):
        return http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=10)

    def send(self, method="POST", path="/v1/messages", body=b"{}", headers=None):
        conn = self.client(self.proxy)
        self.addCleanup(conn.close)
        conn.request(method, path, body, headers or {})
        return conn.getresponse()

    def test_swaps_in_the_token_and_relays_the_answer(self):
        r = self.send(path="/v1/messages?beta=true", body=b'{"a":1}', headers={
            "authorization": "Bearer placeholder", "X-Api-Key": "someone-elses",
            "anthropic-beta": "oauth-2025-04-20"})
        self.assertEqual((r.status, r.read()), (429, b"busy"))
        self.assertEqual(r.getheader("retry-after"), "7")
        self.assertIsNone(r.getheader("set-cookie"))
        path, headers, body = self.api.seen[0]
        headers = {k.lower(): v for k, v in headers.items()}
        self.assertEqual((path, body), ("/v1/messages?beta=true", b'{"a":1}'))
        self.assertEqual(headers["authorization"], f"Bearer {TOKEN}")
        self.assertEqual(headers["anthropic-beta"], "oauth-2025-04-20")
        self.assertNotIn("x-api-key", headers)

    def test_streams_each_event_as_it_arrives(self):
        gate = threading.Event()

        def stream(h):
            h.send_response(200)
            h.send_header("Transfer-Encoding", "chunked")
            h.end_headers()
            h.wfile.write(b"3\r\none\r\n")
            gate.wait(10)  # held until the first event has reached the client
            h.wfile.write(b"3\r\ntwo\r\n0\r\n\r\n")
        self.api.answer = stream
        r = self.send()
        self.assertEqual(r.read1(100), b"one")
        gate.set()
        self.assertEqual(r.read(), b"two")

    def test_a_cut_off_answer_is_not_passed_as_complete(self):
        self.api.answer = cut_off
        with self.assertRaises(http.client.IncompleteRead):
            self.send().read()

    def test_refuses_everything_else(self):
        for method, path in (("POST", "/v1/files"), ("POST", "/v1/oauth/token"),
                             ("POST", "/v1/messages/../files"),
                             ("POST", "/v1/messages/batches"),
                             ("POST", "http://example.com/v1/messages"),
                             ("POST", "//example.com/v1/messages"),
                             ("GET", "/v1/messages"), ("DELETE", "/v1/messages"),
                             ("CONNECT", "api.anthropic.com:443")):
            with self.subTest(method=method, path=path):
                self.assertEqual(self.send(method, path).status, 403)
        self.assertEqual(self.api.seen, [])

    def test_refuses_a_body_without_a_plain_length(self):
        r = self.send(body=iter([b"{}"]), headers={"Transfer-Encoding": "chunked"})
        self.assertEqual(r.status, 411)
        self.assertEqual(self.api.seen, [])

    def test_an_unreachable_api_is_a_502(self):
        def down():
            return http.client.HTTPConnection("127.0.0.1", 1, timeout=2)
        proxy = self.serve(sp.make_handler(TOKEN, down))
        conn = self.client(proxy)
        self.addCleanup(conn.close)
        conn.request("POST", "/v1/messages", b"{}")
        self.assertEqual(conn.getresponse().status, 502)

    def test_the_log_never_holds_the_token(self):
        self.send().read()
        self.send("GET", "/v1/files").read()
        self.assertIn("allowed: /v1/messages 429", self.log.getvalue())
        self.assertIn("refused: GET", self.log.getvalue())
        self.assertNotIn(TOKEN, self.log.getvalue())

    def test_the_real_upstream_is_the_claude_api_over_tls(self):
        conn = sp.connect()
        self.assertIsInstance(conn, http.client.HTTPSConnection)
        self.assertEqual((conn.host, conn.port), ("api.anthropic.com", 443))


if __name__ == "__main__":
    unittest.main()
