"""Ask a running OBS to save its replay buffer, through OBS's own WebSocket server (obs-websocket v5,
built into OBS 28+; Tools > WebSocket Server Settings). No key presses. The password is read from
OBS's own settings file at the moment of the call and never stored by the helper.

Minimal client: one connection per request, plain sockets, no extra packages."""
import base64
import hashlib
import json
import os
import socket
import struct

CONFIG = os.path.join(os.environ.get("APPDATA", ""), "obs-studio", "plugin_config", "obs-websocket", "config.json")


def _config():
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def _send(sock, obj):
    data = json.dumps(obj).encode()
    mask = os.urandom(4)
    n = len(data)
    head = bytes([0x81])                                  # final frame, text
    if n < 126:
        head += bytes([0x80 | n])
    elif n < 65536:
        head += bytes([0x80 | 126]) + struct.pack(">H", n)
    else:
        head += bytes([0x80 | 127]) + struct.pack(">Q", n)
    sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))


def _recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        part = sock.recv(n - len(buf))
        if not part:
            raise ConnectionError("OBS closed the connection")
        buf += part
    return buf


def _recv(sock):
    while True:
        b0, b1 = _recv_exact(sock, 2)
        n = b1 & 0x7F
        if n == 126:
            n = struct.unpack(">H", _recv_exact(sock, 2))[0]
        elif n == 127:
            n = struct.unpack(">Q", _recv_exact(sock, 8))[0]
        mask = _recv_exact(sock, 4) if b1 & 0x80 else None
        data = _recv_exact(sock, n)
        if mask:
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        op = b0 & 0x0F
        if op == 0x8:
            raise ConnectionError("OBS closed the connection")
        if op == 0x1:
            return json.loads(data)


def save_replay(timeout=5.0):
    """-> None when OBS saved its replay, else a short reason (for the log)."""
    try:
        cfg = _config()
    except Exception as e:
        return f"can't read OBS's WebSocket settings ({e.__class__.__name__})"
    if not cfg.get("server_enabled"):
        return "OBS's WebSocket server is switched off (Tools > WebSocket Server Settings)"
    port = int(cfg.get("server_port", 4455))
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    except OSError:
        return "OBS isn't answering (not running?)"
    try:
        key = base64.b64encode(os.urandom(16)).decode()
        sock.sendall((f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                      f"Sec-WebSocket-Protocol: obswebsocket.json\r\n\r\n").encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            part = sock.recv(4096)
            if not part:
                return "OBS refused the connection"
            resp += part
        if b" 101 " not in resp.split(b"\r\n", 1)[0]:
            return "OBS refused the connection"
        hello = _recv(sock)
        ident = {"rpcVersion": 1}
        auth = hello.get("d", {}).get("authentication")
        if auth:
            pw = cfg.get("server_password", "")
            secret = base64.b64encode(hashlib.sha256((pw + auth["salt"]).encode()).digest()).decode()
            ident["authentication"] = base64.b64encode(
                hashlib.sha256((secret + auth["challenge"]).encode()).digest()).decode()
        _send(sock, {"op": 1, "d": ident})
        if _recv(sock).get("op") != 2:
            return "OBS didn't accept the helper"
        _send(sock, {"op": 6, "d": {"requestType": "SaveReplayBuffer", "requestId": "helper-save"}})
        while True:
            msg = _recv(sock)
            if msg.get("op") == 7:
                status = msg["d"].get("requestStatus", {})
                if status.get("result"):
                    return None
                return f"OBS said: {status.get('comment') or status.get('code')}"
    except Exception as e:
        return f"talking to OBS failed ({e.__class__.__name__}: {e})"
    finally:
        try:
            sock.close()
        except Exception:
            pass
