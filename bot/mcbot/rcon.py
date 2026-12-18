"""Minimal Source RCON client (the protocol Minecraft servers speak)."""

import socket
import struct
import threading

AUTH = 3
COMMAND = 2
SENTINEL = 200  # unknown type; Minecraft answers 'Unknown request'
AUTH_FAILED = "RCON authentication failed"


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


class Rcon:
    """Runs commands over one kept-open RCON connection.

    The server logs every new connection, so the bot reuses one instead of
    reconnecting for each status check. Safe to call from several threads.
    """

    def __init__(self, password, host="127.0.0.1", port=25575, connect=socket.create_connection):
        self.password, self.addr, self.connect = password, (host, port), connect
        self.sock = None
        self.next_id = 1
        self.lock = threading.Lock()

    def __call__(self, cmd, timeout=10.0):
        with self.lock:
            reused = self.sock is not None
            try:
                return self._run(cmd, timeout)
            except (OSError, RconError) as e:
                self._close()
                if not reused or str(e) == AUTH_FAILED:
                    raise _wrap(e) from e
            # The kept connection had gone stale (e.g. the server restarted): retry once.
            try:
                return self._run(cmd, timeout)
            except (OSError, RconError) as e:
                self._close()
                raise _wrap(e) from e

    def _ids(self, n):
        first = self.next_id
        self.next_id += n
        return range(first, first + n)

    def _run(self, cmd, timeout):
        if self.sock is None:
            sock = self.connect(self.addr, timeout=timeout)
            self.sock = sock
            (auth,) = self._ids(1)
            _send(sock, auth, AUTH, self.password)
            if _recv(sock)[0] == -1:
                raise RconError(AUTH_FAILED)
        self.sock.settimeout(timeout)
        command, end = self._ids(2)
        _send(self.sock, command, COMMAND, cmd)
        # Long replies arrive in several packets. Send a second, invalid packet:
        # its answer marks the end of the command's reply.
        _send(self.sock, end, SENTINEL, "")
        body = ""
        while True:
            req_id, _, part = _recv(self.sock)
            if req_id == end:
                return body
            if req_id == command:
                body += part

    def _close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            finally:
                self.sock = None


def _wrap(e):
    return e if isinstance(e, RconError) else RconError(f"RCON connection failed: {e}")
