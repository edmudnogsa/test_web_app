import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from main import (  # noqa: E402
    MaxApi,
    Point,
    extract_location,
    format_distance,
    format_duration,
    get_user_id,
    haversine_meters,
    load_points,
    make_yandex_route_url,
    parse_coordinate_cell,
    normalize_address_text,
    looks_like_address,
)


class BotCoreTests(unittest.TestCase):
    def test_loads_workbook_rows(self):
        points = load_points(ROOT / "data" / "list_adress.xlsx")
        self.assertEqual(len(points), 20)
        self.assertEqual(points[0].latitude, 54.751125)

    def test_parse_coordinates(self):
        self.assertEqual(parse_coordinate_cell("54.75, 20.48"), (54.75, 20.48))
        self.assertIsNone(parse_coordinate_cell("bad"))
        self.assertIsNone(parse_coordinate_cell("91, 20"))

    def test_haversine_same_point_is_zero(self):
        self.assertAlmostEqual(haversine_meters(54.7, 20.5, 54.7, 20.5), 0)

    def test_location_extraction(self):
        update = {"message": {"body": {"attachments": [{
            "type": "location", "latitude": 54.7, "longitude": 20.5
        }]}}}
        self.assertEqual(extract_location(update), (54.7, 20.5))

    def test_coordinates_from_plain_text(self):
        update = {"message": {"body": {"text": "54.719551, 20.501225"}}}
        self.assertEqual(extract_location(update), (54.719551, 20.501225))

    def test_address_normalization_ignores_apartment(self):
        self.assertEqual(normalize_address_text("Ленинский проспект, 1, кв. 25"), "Ленинский проспект, 1")
        self.assertEqual(normalize_address_text("ул. Горького 5 квартира 12"), "ул. Горького 5")
        self.assertTrue(looks_like_address("Ленинский проспект 1"))
        self.assertFalse(looks_like_address("Привет, как дела"))

    def test_bot_started_user_id(self):
        self.assertEqual(get_user_id({"update_type": "bot_started", "user": {"user_id": 42}}), 42)

    def test_yandex_route_is_pedestrian(self):
        url = make_yandex_route_url(54.7, 20.5, Point("Address", 54.8, 20.6))
        self.assertIn("rtt=pd", url)
        self.assertIn("54.700000%2C20.500000", url)

    def test_open_app_button_schema(self):
        import asyncio
        from unittest.mock import AsyncMock, MagicMock

        async def run_test():
            api = MaxApi("test-token")
            try:
                response = MagicMock()
                response.raise_for_status.return_value = None
                api.client.post = AsyncMock(return_value=response)
                await api.send_message(
                    123, "locate", with_location_button=True,
                    webapp_url="https://edmudnogsa.github.io/test_web_app/",
                    show_both_location_options=True,
                )
                _, kwargs = api.client.post.call_args
                buttons = kwargs["json"]["attachments"][0]["payload"]["buttons"][0]
                self.assertEqual(len(buttons), 2)
                self.assertEqual(buttons[0]["type"], "request_geo_location")
                self.assertEqual(buttons[1]["type"], "link")
                self.assertEqual(buttons[1]["text"], "🌐 Веб-версия: выбрать точку на карте")
                self.assertEqual(buttons[1]["url"], "https://edmudnogsa.github.io/test_web_app/")
                self.assertNotIn("web_app", buttons[1])
            finally:
                await api.close()

        asyncio.run(run_test())

    def test_three_route_buttons(self):
        """link_buttons produces one inline-keyboard button per route."""
        import asyncio
        from unittest.mock import AsyncMock, MagicMock

        async def run_test():
            api = MaxApi("test-token")
            try:
                resp = MagicMock()
                resp.raise_for_status.return_value = None
                api.client.post = AsyncMock(return_value=resp)
                await api.send_message(
                    123,
                    "Три маршрута",
                    link_buttons=[
                        ("1. 350 м — Улица 1", "https://yandex.ru/maps/?rtext=1"),
                        ("2. 600 м — Улица 2", "https://yandex.ru/maps/?rtext=2"),
                        ("3. 900 м — Улица 3", "https://yandex.ru/maps/?rtext=3"),
                    ],
                )
                _, kw = api.client.post.call_args
                btns = kw["json"]["attachments"][0]["payload"]["buttons"][0]
                self.assertEqual(len(btns), 3)
                for btn in btns:
                    self.assertEqual(btn["type"], "link")
                    self.assertIn("rtext", btn["url"])
            finally:
                await api.close()

        asyncio.run(run_test())

    def test_route_url_can_be_used_as_keyboard_link(self):
        url = make_yandex_route_url(54.7, 20.5, Point("Address", 54.8, 20.6))
        self.assertTrue(url.startswith("https://yandex.ru/maps/?"))
        self.assertIn("rtt=pd", url)

    def test_display_formatting(self):
        self.assertEqual(format_distance(350), "350 м")
        self.assertEqual(format_duration(60), "1 мин")
        self.assertEqual(format_duration(3600), "1 ч")


if __name__ == "__main__":
    unittest.main()
