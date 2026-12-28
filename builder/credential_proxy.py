#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""Credential proxy for the Builder container's Claude API calls.

The session sends plain HTTP here with a placeholder key. The proxy drops
whatever credential headers arrive, adds the token the runner keeps fresh
in TOKEN_FILE, and forwards over HTTPS to the Claude API. Only the Messages
API is forwarded; anything else is refused with 403 and logged. The session
never holds the token (decision 0033).

Runs in its own container, on both the internal network (where the Builder
is) and the default bridge. Log lines carry a method, a path and a status,
never a header or a body.
"""
import asyncio
import os
import re
import ssl

UPSTREAM = "api.anthropic.com"
ALLOWED = re.compile(r"/v1/messages(/count_tokens)?(\?[^ ]*)?")
MAX_BODY = 64 * 1024 * 1024
# Never forwarded: the session's own credentials, and the headers that
# describe a connection, which the proxy sets itself.
DROPPED = {"authorization", "x-api-key", "host", "connection", "keep-alive",
           "proxy-authorization", "proxy-connection", "te", "upgrade",
           "transfer-encoding", "content-length"}


class Refused(Exception):
    def __init__(self, status, why):
        super().__init__(why)
        self.status, self.why = status, why


def parse(head):
    """Return (path, headers, length, shown) for a request head, or raise
    Refused. shown is what a log line may say about the request."""
    lines = head.decode("latin-1").split("\r\n")
    parts = lines[0].split(" ")
    # A bare line break inside a line could pass for a second header upstream.
    if len(parts) != 3 or any("\r" in line or "\n" in line for line in lines):
        raise Refused("400 Bad Request", "a malformed request line")
    method, path, _ = parts
    shown = f"{method[:10]} {path.split('?')[0][:80]}"
    if method != "POST" or not ALLOWED.fullmatch(path):
        raise Refused("403 Forbidden", shown)
    headers = [(k.strip(), v.strip()) for k, _, v in
               (line.partition(":") for line in lines[1:]) if k.strip()]
    lower = {k.lower(): v for k, v in headers}
    if "transfer-encoding" in lower or not lower.get("content-length", "").isdigit():
        raise Refused("411 Length Required", f"{shown} without a length")
    length = int(lower["content-length"])
    if length > MAX_BODY:
        raise Refused("413 Content Too Large", f"{shown} with too large a body")
    return path, headers, length, shown


def upstream_head(path, headers, length, token):
    """The head of the request the Claude API gets: the session's headers
    without its credentials, plus the real one."""
    out = [(k, v) for k, v in headers if k.lower() not in DROPPED]
    out += [("Host", UPSTREAM), ("Authorization", f"Bearer {token}"),
            ("Content-Length", str(length)), ("Connection", "close")]
    return (f"POST {path} HTTP/1.1\r\n"
            + "".join(f"{k}: {v}\r\n" for k, v in out) + "\r\n").encode("latin-1")


async def connect_upstream():
    return await asyncio.open_connection(
        UPSTREAM, 443, ssl=ssl.create_default_context())


async def refuse(writer, status, why):
    print(f"refused: {why}", flush=True)
    writer.write(f"HTTP/1.1 {status}\r\nContent-Length: 0\r\n"
                 "Connection: close\r\n\r\n".encode())
    await writer.drain()
    writer.close()


async def handle(reader, writer, token_file, connect=connect_upstream):
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 30)
    except Exception:
        writer.close()
        return
    try:
        path, headers, length, shown = parse(head)
    except Refused as e:
        return await refuse(writer, e.status, e.why)
    try:
        body = await asyncio.wait_for(reader.readexactly(length), 120)
        with open(token_file) as f:
            token = f.read().strip()
        up_r, up_w = await asyncio.wait_for(connect(), 15)
    except Exception as e:
        return await refuse(writer, "502 Bad Gateway", f"{shown}: {type(e).__name__}")
    up_w.write(upstream_head(path, headers, length, token) + body)
    first = True
    try:
        await up_w.drain()
        # The upstream closes when its response ends, so its bytes pass
        # through as they are, a stream included.
        while data := await up_r.read(65536):
            if first:
                status = data.split(b"\r\n", 1)[0].decode("latin-1")[:40]
                print(f"forwarded: {shown} -> {status}", flush=True)
                first = False
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.IncompleteReadError):
        pass
    finally:
        up_w.close()
        writer.close()


async def main():
    token_file = os.environ["TOKEN_FILE"]
    port = int(os.environ.get("PORT", "8081"))
    server = await asyncio.start_server(
        lambda r, w: handle(r, w, token_file), "0.0.0.0", port)
    print(f"credential proxy on :{port}", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
