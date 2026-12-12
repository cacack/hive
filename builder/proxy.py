#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Chris Clonch
"""Egress proxy for the Builder container: HTTPS CONNECT to allowlisted hosts only.

Runs in its own container, on both the internal network (where the Builder
is) and the default bridge. Anything not on ALLOW is refused with 403 and
logged. Plain HTTP, other methods and other ports are refused too.
"""
import asyncio
import os

ALLOW = {h.strip().lower() for h in os.environ.get("ALLOW", "").split(",") if h.strip()}
PORT = int(os.environ.get("PORT", "8080"))


async def pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.IncompleteReadError):
        pass
    finally:
        writer.close()


async def handle(reader, writer):
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
    except Exception:
        writer.close()
        return
    line = head.split(b"\r\n", 1)[0].decode("latin-1")
    parts = line.split()
    target = parts[1].lower() if len(parts) == 3 and parts[0] == "CONNECT" else ""
    host, _, port = target.rpartition(":")
    if not target or port != "443" or host not in ALLOW:
        print(f"refused: {line[:120]}", flush=True)
        writer.write(b"HTTP/1.1 403 Forbidden\r\n\r\n")
        await writer.drain()
        writer.close()
        return
    try:
        up_r, up_w = await asyncio.wait_for(asyncio.open_connection(host, 443), 10)
    except Exception as e:
        print(f"upstream failed: {host}: {e}", flush=True)
        writer.write(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
        await writer.drain()
        writer.close()
        return
    print(f"allowed: {host}", flush=True)
    writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
    await writer.drain()
    await asyncio.gather(pipe(reader, up_w), pipe(up_r, writer))


async def main():
    server = await asyncio.start_server(handle, "0.0.0.0", PORT)
    print(f"egress proxy on :{PORT}, allow={sorted(ALLOW)}", flush=True)
    async with server:
        await server.serve_forever()


asyncio.run(main())
