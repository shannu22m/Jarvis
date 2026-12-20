"""
JARVIS — Weather Integration
═══════════════════════════

Fetches real-time weather data using OpenWeatherMap (free tier).
Falls back to graceful error message if API key not configured.
"""

from __future__ import annotations

from typing import Any, Optional

import requests

from config.settings import settings
from core.logger import get_logger

log = get_logger(__name__)

_BASE_URL = "https://api.openweathermap.org/data/2.5"


class WeatherClient:
    """OpenWeatherMap API client for current weather and forecasts."""

    def __init__(self, api_key: Optional[str] = None) -> None:
        self.api_key = api_key or settings.openweather_api_key

    def get_current(self, city: str = "London", units: str = "metric") -> dict[str, Any]:
        """Get current weather for a city."""
        if not self.api_key:
            return {"error": "No OpenWeatherMap API key configured. Add OPENWEATHER_API_KEY to .env"}

        try:
            response = requests.get(
                f"{_BASE_URL}/weather",
                params={"q": city, "appid": self.api_key, "units": units},
                timeout=5,
            )
            response.raise_for_status()
            data = response.json()

            return {
                "city": data.get("name"),
                "country": data.get("sys", {}).get("country"),
                "temperature": data.get("main", {}).get("temp"),
                "feels_like": data.get("main", {}).get("feels_like"),
                "humidity": data.get("main", {}).get("humidity"),
                "description": data.get("weather", [{}])[0].get("description", ""),
                "wind_speed": data.get("wind", {}).get("speed"),
                "units": units,
            }
        except requests.RequestException as exc:
            log.error(f"Weather API error: {exc}")
            return {"error": str(exc)}

    def format_response(self, city: str = "London") -> str:
        """Return a human-readable weather string."""
        data = self.get_current(city)
        if "error" in data:
            return f"I couldn't get weather data: {data['error']}"

        unit_sym = "°C" if data.get("units") == "metric" else "°F"
        return (
            f"Current weather in {data['city']}, {data['country']}: "
            f"{data['temperature']:.0f}{unit_sym}, {data['description'].capitalize()}. "
            f"Humidity: {data['humidity']}%, Wind: {data['wind_speed']} m/s."
        )


# ── Singleton ─────────────────────────────────────────────────────────────────
weather_client = WeatherClient()
