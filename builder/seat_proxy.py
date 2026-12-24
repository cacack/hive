#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""The Builder's way out when it runs on a Claude Code seat (decision 0033).

A seat token lives for a year, so the session's container never holds it.
The session sends plain HTTP here with a placeholder; this adds the real
token and forwards to the Claude API over TLS. It replaces proxy.py in this
mode, so it is also the only way out: only the calls on ALLOW are forwarded,
and always to one host. Anything else is refused and logged.
"""
import http.client
import http.server
import os
import re
import urllib.parse

UPSTREAM = "api.anthropic.com"
ALLOW = {"/v1/messages", "/v1/messages/count_tokens"}  # POST only
MAX_BODY = 64 * 1024 * 1024
TIMEOUT = 600  # seconds without a byte, from either side
# Never forwarded from the session: its credentials, and what belongs to the
# one connection it made.
DROP_REQUEST = {"authorization", "x-api-key", "cookie", "host",
                "content-length", "transfer-encoding", "connection",
                "keep-alive", "proxy-authorization", "proxy-connection",
                "te", "trailer", "upgrade", "expect"}
# `date` and `server` too: send_response writes its own.
DROP_RESPONSE = {"transfer-encoding", "connection", "keep-alive",
                 "set-cookie", "trailer", "upgrade", "date", "server"}


def connect():
    return http.client.HTTPSConnection(UPSTREAM, 443, timeout=TIMEOUT)


def make_handler(token, connect=connect):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = TIMEOUT

        def refuse(self, code, why):
            print(f"refused: {self.command} {self.path[:120]!r}: {why}",
                  flush=True)
            self.close_connection = True
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()

        def do_POST(self):
            url = urllib.parse.urlsplit(self.path)
            if url.scheme or url.netloc or url.path not in ALLOW:
                return self.refuse(403, "not on the allowlist")
            length = self.headers.get("Content-Length", "")
            if (not re.fullmatch(r"[0-9]{1,12}", length)
                    or "Transfer-Encoding" in self.headers):
                return self.refuse(411, "no plain Content-Length")
            if int(length) > MAX_BODY:
                return self.refuse(413, "body too large")
            body = self.rfile.read(int(length))
            headers = {k: v for k, v in self.headers.items()
                       if k.lower() not in DROP_REQUEST}
            headers["Authorization"] = f"Bearer {token}"
            target = url.path + (f"?{url.query}" if url.query else "")
            upstream = connect()
            try:
                try:
                    upstream.request("POST", target, body, headers)
                    answer = upstream.getresponse()
                except (OSError, http.client.HTTPException, ValueError) as e:
                    # The type only: a message could quote a header.
                    return self.refuse(502, f"upstream {type(e).__name__}")
                print(f"allowed: {url.path} {answer.status}", flush=True)
                self.relay(answer)
            finally:
                upstream.close()

        def relay(self, answer):
            """Stream the answer as it arrives. If either side breaks off,
            close without ending the body, so the session sees a cut-off
            answer and not a short one."""
            self.send_response(answer.status)
            sized = False
            for name, value in answer.getheaders():
                if name.lower() in DROP_RESPONSE:
                    continue
                sized = sized or name.lower() == "content-length"
                self.send_header(name, value)
            if not sized:
                self.send_header("Transfer-Encoding", "chunked")
            try:
                self.end_headers()
                while data := answer.read1(65536):
                    self.wfile.write(data if sized else
                                     b"%x\r\n%s\r\n" % (len(data), data))
                    self.wfile.flush()
                if not sized:
                    self.wfile.write(b"0\r\n\r\n")
                elif answer.length:  # upstream closed before the full length
                    self.close_connection = True
            except (OSError, http.client.HTTPException) as e:
                print(f"cut off: {type(e).__name__}", flush=True)
                self.close_connection = True

        def do_refused(self):
            self.refuse(403, "method not allowed")

        do_GET = do_HEAD = do_PUT = do_PATCH = do_DELETE = do_refused
        do_CONNECT = do_OPTIONS = do_refused

        def log_message(self, *args):
            pass  # the prints above are the log

    return Handler


def main():
    token = os.environ.get("CLAUDE_CODE_OAUTH_TOKEN", "").strip()
    if not re.fullmatch(r"[\x21-\x7e]+", token):
        raise SystemExit("CLAUDE_CODE_OAUTH_TOKEN is empty or not one token")
    port = int(os.environ.get("PORT", "8080"))
    server = http.server.ThreadingHTTPServer(("0.0.0.0", port),
                                             make_handler(token))
    print(f"seat proxy on :{port}, upstream={UPSTREAM}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
