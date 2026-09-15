import unittest
from unittest.mock import patch

import dodge_bot


class MultiplayerRoutingTests(unittest.TestCase):
    def tearDown(self) -> None:
        dodge_bot.PLAYER_INDEX = None

    @patch("dodge_bot.requests.get")
    def test_explicit_p3_is_sent_as_zero_based_index(self, request_get) -> None:
        request_get.return_value.json.return_value = {"success": True}
        dodge_bot.PLAYER_INDEX = 2

        dodge_bot.get("/api/player_pos")

        request_get.assert_called_once_with(
            dodge_bot.BASE + "/api/player_pos",
            params={"player_index": 2},
            timeout=2,
        )

    @patch("dodge_bot.requests.post")
    def test_move_is_scoped_to_selected_player(self, request_post) -> None:
        request_post.return_value.json.return_value = {"success": True}
        dodge_bot.PLAYER_INDEX = 1

        dodge_bot.post("/api/move", {"x": 1, "y": 0})

        request_post.assert_called_once_with(
            dodge_bot.BASE + "/api/move",
            json={"x": 1, "y": 0, "player_index": 1},
            timeout=2,
        )

    @patch("dodge_bot.requests.get")
    def test_automatic_mode_preserves_solo_support(self, request_get) -> None:
        request_get.return_value.json.return_value = {"success": True}

        dodge_bot.get("/api/player_pos")

        request_get.assert_called_once_with(
            dodge_bot.BASE + "/api/player_pos", params=None, timeout=2
        )


if __name__ == "__main__":
    unittest.main()
