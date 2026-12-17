import socket
import struct
import threading
import unittest

from mcbot.rcon import RconError, rcon_command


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
    def __init__(self, password, replies):
        self.password = password
        self.replies = replies
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        conn, _ = self.sock.accept()
        with conn:
            req_id, ptype, body = _read_packet(conn)
            assert ptype == 3
            ok = body == self.password
            conn.sendall(_packet(req_id if ok else -1, 2, ""))
            if not ok:
                return
            req_id, ptype, body = _read_packet(conn)
            reply = self.replies.get(body, "")
            chunks = [reply[i:i + 4096] for i in range(0, len(reply), 4096)] or [""]
            for c in chunks:
                conn.sendall(_packet(req_id, 0, c))
            # Minecraft answers an unknown packet type with "Unknown request"
            sentinel_id, _, _ = _read_packet(conn)
            conn.sendall(_packet(sentinel_id, 0, "Unknown request c8"))


class RconTest(unittest.TestCase):
    def test_auth_and_command_returns_body(self):
        srv = FakeRcon("pw", {"list": "There are 0 of a maximum of 20 players online"})
        out = rcon_command("list", "pw", port=srv.port)
        self.assertEqual(out, "There are 0 of a maximum of 20 players online")

    def test_long_reply_split_across_packets_is_joined(self):
        long = "x" * 9000
        srv = FakeRcon("pw", {"help": long})
        self.assertEqual(rcon_command("help", "pw", port=srv.port), long)

    def test_bad_password_raises(self):
        srv = FakeRcon("pw", {})
        with self.assertRaises(RconError):
            rcon_command("list", "wrong", port=srv.port)

    def test_connection_refused_raises(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        with self.assertRaises(RconError):
            rcon_command("list", "pw", port=port, timeout=2)


if __name__ == "__main__":
    unittest.main()
