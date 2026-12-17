"""Minimal Source RCON client (the protocol Minecraft servers speak)."""

import socket
import struct

AUTH = 3
COMMAND = 2


class RconError(Exception):
    pass


def _send(sock, req_id, ptype, body):
    payload = struct.pack("<ii", req_id, ptype) + body.encode() + b"\x00\x00"
    sock.sendall(struct.pack("<i", len(payload)) + payload)


def _recv_exact(sock, n):
    data = b""
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise RconError("connection closed by server")
        data += chunk
    return data


def _recv(sock):
    (length,) = struct.unpack("<i", _recv_exact(sock, 4))
    data = _recv_exact(sock, length)
    req_id, ptype = struct.unpack("<ii", data[:8])
    return req_id, ptype, data[8:-2].decode(errors="replace")


def rcon_command(cmd, password, host="127.0.0.1", port=25575, timeout=10.0):
    """Run one command over RCON and return the server's reply text."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            _send(sock, 1, AUTH, password)
            req_id, _, _ = _recv(sock)
            if req_id == -1:
                raise RconError("RCON authentication failed")
            _send(sock, 2, COMMAND, cmd)
            _, _, body = _recv(sock)
            return body
    except OSError as e:
        raise RconError(f"RCON connection failed: {e}") from e
