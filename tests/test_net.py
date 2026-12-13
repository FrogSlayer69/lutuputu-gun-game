"""Room registration handshake regressions."""
import json
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from src.net import RoomNetworkManager


class FakeBridge:
    def __init__(self):
        self.sent = []
        self.inbox = []

    def isEdgeOpen(self):
        return 1

    def isConnectingEdge(self):
        return 0

    def send(self, raw):
        self.sent.append(json.loads(raw))

    def poll(self):
        messages = json.dumps(self.inbox)
        self.inbox = []
        return messages


class RoomHandshakeTests(unittest.TestCase):
    def test_host_retries_registration_until_worker_acknowledges(self):
        manager = RoomNetworkManager()
        manager.active = True
        manager.is_host = True
        manager.room_code = "ABCDE"
        manager.my_slot = 0  # Hosts reserve their local slot before Worker registration.
        manager.my_uid = "host-token"
        manager.my_join_info = {
            "t": "join_req",
            "code": manager.room_code,
            "token": manager.my_uid,
            "is_creator": True,
        }
        bridge = FakeBridge()
        platform_module = SimpleNamespace(window=SimpleNamespace(LutuNet=bridge))

        with patch("src.net.IS_WEB", True), patch.dict(sys.modules, {"platform": platform_module}):
            manager.update_lobby(0.9)
            manager.update_lobby(0.9)

            join_packets = [packet for packet in bridge.sent if packet.get("t") == "join_req"]
            self.assertEqual(len(join_packets), 2)
            self.assertTrue(all(packet.get("is_creator") for packet in join_packets))

            bridge.inbox = [{"t": "joined_ack", "slot": 0, "name": "HOST", "char_idx": 0}]
            manager.update_lobby(0.01)
            self.assertTrue(manager._edge_joined)

            manager.update_lobby(1.0)
            join_packets = [packet for packet in bridge.sent if packet.get("t") == "join_req"]
            self.assertEqual(len(join_packets), 2)


if __name__ == "__main__":
    unittest.main()
