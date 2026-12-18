import socket
import struct
import threading
import unittest

from mcbot.rcon import Rcon, RconError


def _read_packet(conn):
    raw = b""
    while len(raw) < 4:
        raw += conn.recv(4 - len(raw))
    (length,) = struct.unpack("<i", raw)
    data = b""
    while len(data) < length:
        data += conn.recv(length - len(data))
    req_id, ptype = struct.unpack("<ii", data[:8])
    return req_id, ptype, data[8:-2].decode()


def _packet(req_id, ptype, body):
    payload = struct.pack("<ii", req_id, ptype) + body.encode() + b"\x00\x00"
    return struct.pack("<i", len(payload)) + payload


class FakeRcon:
    """Speaks RCON like Minecraft; `drop_after` closes a connection after that many commands."""

    def __init__(self, password, replies, drop_after=None):
        self.password = password
        self.replies = replies
        self.drop_after = drop_after
        self.connections = 0
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            conn, _ = self.sock.accept()
            self.connections += 1
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        with conn:
            req_id, ptype, body = _read_packet(conn)
            assert ptype == 3
            ok = body == self.password
            conn.sendall(_packet(req_id if ok else -1, 2, ""))
            if not ok:
                return
            served = 0
            while self.drop_after is None or served < self.drop_after:
                try:
                    req_id, ptype, body = _read_packet(conn)
                except (OSError, struct.error):
                    return
                reply = self.replies.get(body, "")
                chunks = [reply[i:i + 4096] for i in range(0, len(reply), 4096)] or [""]
                for c in chunks:
                    conn.sendall(_packet(req_id, 0, c))
                # Minecraft answers an unknown packet type with "Unknown request"
                sentinel_id, _, _ = _read_packet(conn)
                conn.sendall(_packet(sentinel_id, 0, "Unknown request c8"))
                served += 1


class RconTest(unittest.TestCase):
    def test_auth_and_command_returns_body(self):
        srv = FakeRcon("pw", {"list": "There are 0 of a maximum of 20 players online"})
        out = Rcon("pw", port=srv.port)("list")
        self.assertEqual(out, "There are 0 of a maximum of 20 players online")

    def test_commands_share_one_connection(self):
        srv = FakeRcon("pw", {"list": "a", "help": "b"})
        rcon = Rcon("pw", port=srv.port)
        self.assertEqual([rcon("list"), rcon("help"), rcon("list")], ["a", "b", "a"])
        self.assertEqual(srv.connections, 1)

    def test_reconnects_when_server_closed_connection(self):
        srv = FakeRcon("pw", {"list": "a"}, drop_after=1)
        rcon = Rcon("pw", port=srv.port)
        self.assertEqual([rcon("list"), rcon("list")], ["a", "a"])
        self.assertEqual(srv.connections, 2)

    def test_long_reply_split_across_packets_is_joined(self):
        long = "x" * 9000
        srv = FakeRcon("pw", {"help": long})
        self.assertEqual(Rcon("pw", port=srv.port)("help"), long)

    def test_bad_password_raises(self):
        srv = FakeRcon("pw", {})
        with self.assertRaises(RconError):
            Rcon("wrong", port=srv.port)("list")

    def test_connection_refused_raises(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        with self.assertRaises(RconError):
            Rcon("pw", port=port)("list", timeout=2)


if __name__ == "__main__":
    unittest.main()
