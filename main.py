from __future__ import annotations

import asyncio
import logging
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import ssl
import unicodedata

import httpx
from dotenv import load_dotenv
from openpyxl import load_workbook

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

API_BASE = "https://platform-api2.max.ru"
MAPS_BASE = "https://yandex.ru/maps/"
MAX_LONG_POLL_SECONDS = 90
NEARBY_CANDIDATES = 5
UPDATE_TYPES = ["bot_started", "message_created", "message_callback"]

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("max-nearest-point")


@dataclass(frozen=True, slots=True)
class Point:
    address: str
    latitude: float
    longitude: float


def parse_coordinate_cell(value: Any) -> tuple[float, float] | None:
    """Parse spreadsheet cell formatted as 'latitude, longitude'."""
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"\s*(-?\d+(?:[.,]\d+)?)\s*,\s*(-?\d+(?:[.,]\d+)?)\s*", value)
    if not match:
        return None
    lat, lon = (float(part.replace(",", ".")) for part in match.groups())
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def load_points(path: Path) -> list[Point]:
    if not path.is_file():
        raise FileNotFoundError(f"Файл со списком адресов не найден: {path}")
    workbook = load_workbook(path, read_only=True, data_only=True)
    points: list[Point] = []
    invalid_rows: list[int] = []
    try:
        for row_number, row in enumerate(workbook.active.iter_rows(values_only=True), start=1):
            if len(row) < 4:
                invalid_rows.append(row_number)
                continue
            coordinates = parse_coordinate_cell(row[3])
            address = str(row[2]).strip() if row[2] is not None else ""
            if coordinates is None or not address:
                invalid_rows.append(row_number)
                continue
            points.append(Point(address=address, latitude=coordinates[0], longitude=coordinates[1]))
    finally:
        workbook.close()
    if not points:
        raise ValueError("В столбцах C–D не найдено ни одного адреса с координатами")
    if invalid_rows:
        logger.warning("Пропущены строки таблицы с некорректными данными: %s", invalid_rows)
    return points


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6_371_000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(min(1.0, a)))


def make_yandex_route_url(origin_lat: float, origin_lon: float, point: Point) -> str:
    params = {
        "rtext": f"{origin_lat:.6f},{origin_lon:.6f}~{point.latitude:.6f},{point.longitude:.6f}",
        "rtt": "pd",
    }
    return f"{MAPS_BASE}?{urlencode(params)}"


class AddressGeocoder:
    """Resolve user-entered Kaliningrad addresses using Yandex Maps search."""

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key
        self.client = httpx.AsyncClient(
            base_url="https://geocode-maps.yandex.ru/1.x/",
            timeout=httpx.Timeout(10.0, connect=5.0),
            verify=ssl.create_default_context(),
        )

    async def close(self) -> None:
        await self.client.aclose()

    async def geocode(self, query: str) -> tuple[float, float] | None:
        response = await self.client.get("", params={
            "apikey": self.api_key,
            "geocode": f"Калининград, {query}",
            "format": "json",
            "lang": "ru_RU",
            "results": 1,
        })
        response.raise_for_status()
        features = response.json().get("response", {}).get("GeoObjectCollection", {}).get("featureMember", [])
        if not features:
            return None
        position = features[0]["GeoObject"]["Point"]["pos"].split()
        lon, lat = map(float, position)
        return (lat, lon) if -90 <= lat <= 90 and -180 <= lon <= 180 else None


class MaxApi:
    def __init__(self, token: str) -> None:
        self.client = httpx.AsyncClient(
            base_url=API_BASE,
            headers={"Authorization": token},
            timeout=httpx.Timeout(100.0, connect=10.0),
            follow_redirects=True,
            verify=ssl.create_default_context(),
        )

    async def close(self) -> None:
        await self.client.aclose()

    async def get_updates(self, marker: int | None) -> dict[str, Any]:
        params: dict[str, Any] = {"timeout": MAX_LONG_POLL_SECONDS, "limit": 100}
        if marker is not None:
            params["marker"] = marker
        params["types"] = ",".join(UPDATE_TYPES)
        response = await self.client.get("/updates", params=params)
        response.raise_for_status()
        return response.json()

    async def send_message(
        self,
        user_id: int | str,
        text: str,
        *,
        with_location_button: bool = False,
        link_button: tuple[str, str] | None = None,
        link_buttons: list[tuple[str, str]] | None = None,
        webapp_url: str | None = None,
        webapp_name: str | None = None,
        show_both_location_options: bool = False,
    ) -> None:
        payload: dict[str, Any] = {"text": text}
        buttons: list[dict[str, Any]] = []
        if with_location_button:
            buttons.append({
                "type": "request_geo_location",
                "text": "📱 Приложение MAX: отправить геопозицию",
                "quick": False,
            })
            if show_both_location_options and webapp_url and not webapp_name:
                buttons.append({"type": "link", "text": "🌐 Веб-версия: выбрать точку на карте", "url": webapp_url})
            elif show_both_location_options and webapp_name:
                buttons.append({"type": "open_app", "text": "🌐 Веб-версия: определить на карте", "web_app": webapp_name.lstrip("@")})
        if link_button:
            title, url = link_button
            buttons.append({"type": "link", "text": title, "url": url})
        if link_buttons:
            buttons.extend(
                {"type": "link", "text": title, "url": url}
                for title, url in link_buttons
            )
        # If no mini-app name is configured, `webapp_url` is a browser-link fallback.
        if webapp_name and not with_location_button:
            buttons.append({"type": "open_app", "text": "📍 Открыть приложение", "web_app": webapp_name.lstrip("@")})
        elif webapp_url and not with_location_button:
            buttons.append({"type": "link", "text": "📍 Открыть приложение", "url": webapp_url})
        if buttons:
            payload["attachments"] = [{
                "type": "inline_keyboard",
                "payload": {"buttons": [buttons]},
            }]
        response = await self.client.post("/messages", params={"user_id": user_id}, json=payload)
        response.raise_for_status()


class RouterClient:
    """OSRM-compatible foot routing endpoint; requires a provider with foot profile."""
    def __init__(self, base_url: str, profile: str = "foot") -> None:
        self.base_url = base_url.rstrip("/")
        self.profile = profile
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(8.0, connect=3.0),
            verify=ssl.create_default_context(),
        )

    async def close(self) -> None:
        await self.client.aclose()

    async def route(self, origin_lat: float, origin_lon: float, point: Point) -> tuple[float, float] | None:
        # OSRM route coordinates are longitude,latitude. Profile must be configured by the provider.
        url = (
            f"{self.base_url}/route/v1/{self.profile}/"
            f"{origin_lon:.6f},{origin_lat:.6f};{point.longitude:.6f},{point.latitude:.6f}"
        )
        try:
            response = await self.client.get(url, params={"overview": "false", "alternatives": "false"})
            response.raise_for_status()
            data = response.json()
            if data.get("code") != "Ok" or not data.get("routes"):
                return None
            route = data["routes"][0]
            distance, duration = float(route["distance"]), float(route["duration"])
            if distance <= 0 or duration <= 0:
                return None
            return distance, duration
        except httpx.ConnectError as exc:
            logger.warning("Маршрутный сервис недоступен (%s)", type(exc).__name__)
            return None
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            logger.warning("Не удалось получить маршрут (%s)", type(exc).__name__)
            return None

    async def nearest(self, user_lat: float, user_lon: float, points: list[Point]) -> tuple[Point, float, float] | None:
        ranked = sorted(
            ((haversine_meters(user_lat, user_lon, p.latitude, p.longitude), p) for p in points),
            key=lambda item: item[0],
        )[:NEARBY_CANDIDATES]
        results = await asyncio.gather(*(
            self.route(user_lat, user_lon, point) for _, point in ranked
        ))
        viable = [
            (point, distance, duration)
            for (_, point), result in zip(ranked, results, strict=True)
            if result is not None
            for distance, duration in [result]
        ]
        if not viable:
            return None
        return min(viable, key=lambda item: item[2])


def extract_location(update: dict[str, Any]) -> tuple[float, float] | None:
    message = update.get("message") or {}
    body = message.get("body") or {}
    for attachment in body.get("attachments") or []:
        if attachment.get("type") != "location":
            continue
        try:
            lat, lon = float(attachment["latitude"]), float(attachment["longitude"])
        except (KeyError, TypeError, ValueError):
            return None
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return lat, lon
    text = str(body.get("text") or "").strip()
    match = re.fullmatch(
        r"\s*(-?\d{1,2}(?:[.,]\d+)?)\s*[,; ]\s*(-?\d{1,3}(?:[.,]\d+)?)\s*",
        text,
    )
    if match:
        lat, lon = (float(part.replace(",", ".")) for part in match.groups())
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return lat, lon
    return None


def get_user_id(update: dict[str, Any]) -> int | str | None:
    user = update.get("user") or {}
    if user.get("user_id") is not None:
        return user["user_id"]
    message = update.get("message") or {}
    sender = message.get("sender") or {}
    return sender.get("user_id") or sender.get("id")


def get_message_text_raw(update: dict[str, Any]) -> str:
    message = update.get("message") or {}
    return str((message.get("body") or {}).get("text") or "").strip()


def get_message_text(update: dict[str, Any]) -> str:
    return get_message_text_raw(update).lower()


def normalize_address_text(text: str) -> str:
    """Normalize punctuation and common Russian apartment suffixes."""
    text = unicodedata.normalize("NFKC", text).strip()
    text = re.sub(r"(?i)(?:,?\s*(?:кв(?:артира)?|ап(?:артамент)?|пом(?:ещение)?)\.?\s*#?\s*[\w/-]+)$", "", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s*([,.;])\s*", r"\1 ", text)
    return text.strip(" ,.;")


def looks_like_address(text: str) -> bool:
    normalized = normalize_address_text(text)
    # Require at least one digit for a house number; avoids geocoding arbitrary chat text.
    return bool(normalized and re.search(r"\d", normalized) and len(normalized) <= 180)


def format_distance(meters: float) -> str:
    if meters < 1000:
        return f"{round(meters / 10) * 10:.0f} м"
    return f"{meters / 1000:.1f} км".replace(".", ",")


def format_duration(seconds: float) -> str:
    minutes = max(1, round(seconds / 60))
    hours, remainder = divmod(minutes, 60)
    if hours:
        return f"{hours} ч {remainder} мин" if remainder else f"{hours} ч"
    return f"{minutes} мин"


async def send_nearest_route(
    max_api: MaxApi,
    user_id: int | str,
    origin_lat: float,
    origin_lon: float,
    points: list[Point],
    *,
    origin_label: str = "вашего местоположения",
) -> None:
    nearest_points = sorted(
        (
            (haversine_meters(origin_lat, origin_lon, point.latitude, point.longitude), point)
            for point in points
        ),
        key=lambda item: item[0],
    )[:3]
    if not nearest_points:
        await max_api.send_message(user_id, "Не удалось найти адреса для построения маршрута.")
        return

    buttons = []
    for index, (distance, point) in enumerate(nearest_points, start=1):
        link = make_yandex_route_url(origin_lat, origin_lon, point)
        buttons.append((f"{index}. {format_distance(distance)} — {point.address}", link))

    summary = "\n".join(
        f"{index}. {point.address} — {format_distance(distance)}"
        for index, (distance, point) in enumerate(nearest_points, start=1)
    )
    text = (
        f"Три ближайших адреса от {origin_label} (по расстоянию по прямой):\n"
        f"{summary}\n\n"
        "Нажмите кнопку нужного адреса, чтобы открыть пеший маршрут в Яндекс Картах."
    )
    await max_api.send_message(user_id, text, link_buttons=buttons)
    await max_api.send_message(
        user_id,
        "Нужен маршрут из другого места? Выберите способ ниже или отправьте адрес сообщением.",
        with_location_button=True,
        webapp_url=os.getenv("WEBAPP_URL", "").strip() or None,
        webapp_name=os.getenv("MAX_WEBAPP_NAME", "").strip().lstrip("@") or None,
        show_both_location_options=True,
    )


async def run() -> None:
    token = os.getenv("MAX_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Укажите MAX_BOT_TOKEN в файле .env")
    spreadsheet = Path(os.getenv("ADDRESSES_FILE", str(BASE_DIR / "data" / "list_adress.xlsx")))
    points = load_points(spreadsheet)
    logger.info("Загружено адресов: %d", len(points))

    max_api = MaxApi(token)
    webapp_url = os.getenv("WEBAPP_URL", "").strip()
    webapp_name = os.getenv("MAX_WEBAPP_NAME", "").strip().lstrip("@") or None
    yandex_geocoder_key = os.getenv("YANDEX_GEOCODER_API_KEY", "").strip()
    geocoder = AddressGeocoder(yandex_geocoder_key) if yandex_geocoder_key else None
    if webapp_url and not webapp_url.startswith("https://"):
        raise RuntimeError("WEBAPP_URL должен начинаться с https://")
    marker: int | None = None
    try:
        while True:
            try:
                result = await max_api.get_updates(marker)
            except httpx.HTTPStatusError as exc:
                logger.error("MAX API вернул HTTP %s", exc.response.status_code)
                await asyncio.sleep(3)
                continue
            except httpx.HTTPError:
                logger.exception("Ошибка связи с MAX API")
                await asyncio.sleep(3)
                continue

            new_marker = result.get("marker")
            for update in result.get("updates", []):
                user_id = get_user_id(update)
                if user_id is None:
                    continue
                update_type = update.get("update_type")
                if update_type == "bot_started":
                    await max_api.send_message(
                        user_id,
                        "Привет! Выберите способ: отправить геопозицию кнопкой для приложения MAX или открыть мини-приложение для веб-версии. Также можно написать адрес в Калининграде, например: Ленинский проспект 1, кв. 12.",
                        with_location_button=True,
                        webapp_url=webapp_url or None,
                        webapp_name=webapp_name,
                        show_both_location_options=True,
                    )
                    continue
                if update_type == "message_callback":
                    continue
                location = extract_location(update)
                if location is not None:
                    user_lat, user_lon = location
                    await send_nearest_route(max_api, user_id, user_lat, user_lon, points)
                    continue
                elif geocoder is not None and looks_like_address(get_message_text_raw(update)):
                    raw_address = get_message_text_raw(update)
                    query = normalize_address_text(raw_address)
                    try:
                        geocoded = await geocoder.geocode(query)
                    except httpx.HTTPError as exc:
                        logger.warning("Не удалось найти адрес в Яндексе (%s)", type(exc).__name__)
                        await max_api.send_message(user_id, "Сервис поиска адресов временно недоступен. Попробуйте отправить геопозицию или повторить позже.")
                        continue
                    if geocoded is None:
                        await max_api.send_message(user_id, "Не удалось найти этот адрес в Калининграде. Напишите улицу и номер дома, например: Ленинский проспект 1. Квартиру указывать не нужно.")
                        continue
                    await send_nearest_route(max_api, user_id, geocoded[0], geocoded[1], points, origin_label=f"{query}, Калининград")
                    continue
                elif get_message_text(update) in {"/start", "start", "начать", "адрес", "ближайший адрес", "📍 отправить геопозицию повторно"}:
                    await max_api.send_message(
                        user_id,
                        "Нажмите одну из кнопок для отправки геопозиции или отправьте адрес в Калининграде текстом (улица и номер дома, квартиру можно указать — она будет проигнорирована).",
                        with_location_button=True,
                        webapp_url=webapp_url or None,
                        webapp_name=webapp_name,
                        show_both_location_options=True,
                    )
                continue


            if isinstance(new_marker, int):
                marker = new_marker

    finally:
        await max_api.close()
        if geocoder is not None:
            await geocoder.close()


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        logger.info("Бот остановлен")
