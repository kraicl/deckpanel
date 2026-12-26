# SPDX-License-Identifier: GPL-3.0-or-later
"""Weather and forecast of a city, from Open-Meteo.com (free, no account or key)."""
import datetime
import json
import time
import urllib.parse
import urllib.request

from deckpanel import Source, Tile, draw_mono, text, theme

SEARCH = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
KEEP = 900  # seconds until the weather is fetched again
RETRY = 15  # the same after an error
OUTDATED = 3 * 3600  # older values are no longer shown as the current weather
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# WMO weather codes: up to this code -> description, icon by day, icon by night
CODES = [
    (0, "Clear", "weather-clear", "weather-clear-night"),
    (2, "Partly cloudy", "weather-few-clouds", "weather-few-clouds-night"),
    (3, "Overcast", "weather-overcast", "weather-overcast"),
    (48, "Fog", "weather-fog", "weather-fog"),
    (55, "Drizzle", "weather-showers-scattered", "weather-showers-scattered"),
    (57, "Freezing drizzle", "weather-freezing-rain", "weather-freezing-rain"),
    (65, "Rain", "weather-showers", "weather-showers"),
    (67, "Freezing rain", "weather-freezing-rain", "weather-freezing-rain"),
    (77, "Snow", "weather-snow", "weather-snow"),
    (82, "Showers", "weather-showers-day", "weather-showers-night"),
    (86, "Snow showers", "weather-snow-scattered-day", "weather-snow-scattered-night"),
    (99, "Thunderstorm", "weather-storm", "weather-storm"),
]


def describe(code, day=True):
    """(text, icon) for a WMO weather code."""
    for last, name, by_day, by_night in CODES:
        if code is not None and code <= last:
            return name, by_day if day else by_night
    return "", "weather-none-available"


def fetch(url, **params):
    with urllib.request.urlopen(f"{url}?{urllib.parse.urlencode(params)}", timeout=5) as r:
        return json.load(r)


class Weather(Source):
    """Weather of all cities the tiles ask for. Called every round, but each city is only fetched when it is due."""

    def __init__(self, app=None):
        super().__init__(app)
        self.places = {}  # city as typed in -> its search result, None if there is no such city
        self.reports = {}  # city as typed in -> {"time", "temp", "code", "day", "days": [(date, code, low, high)]}
        self.failed = set()  # cities whose last query failed
        self._due = {}  # city -> time.time() of the next query; that clock also runs while the Deck sleeps

    def refresh(self):
        for city in self.wanted("city"):
            if city and time.time() >= self._due.get(city, 0):
                self._due[city] = time.time() + KEEP
                try:
                    self._query(city)
                    self.failed.discard(city)
                except (OSError, ValueError, LookupError, TypeError):  # offline or an unexpected answer
                    self.failed.add(city)
                    self._due[city] = time.time() + RETRY
                if self.app:
                    self.changed()  # don't let this city wait for the others

    def _query(self, city):
        if city not in self.places:
            found = fetch(SEARCH, name=city, count=1, language="en").get("results")
            self.places[city] = found[0] if found else None
        place = self.places[city]
        if not place:
            return
        data = fetch(FORECAST, latitude=place["latitude"], longitude=place["longitude"], timezone="auto",
                     forecast_days=5, current="temperature_2m,weather_code,is_day",
                     daily="weather_code,temperature_2m_min,temperature_2m_max")
        now, daily = data["current"], data["daily"]
        self.reports[city] = {
            "time": time.time(), "temp": now["temperature_2m"], "code": now["weather_code"], "day": bool(now["is_day"]),
            "days": list(zip(daily["time"], daily["weather_code"], daily["temperature_2m_min"],
                             daily["temperature_2m_max"]))}

    def demo(self):
        self.places = {"": {"name": "Berlin"}}
        self.reports = {"": {"time": time.time(), "temp": 21.4, "code": 2, "day": True, "days": [
            ("2026-06-01", 2, 12, 23), ("2026-06-02", 0, 14, 26), ("2026-06-03", 61, 13, 19),
            ("2026-06-04", 95, 12, 18), ("2026-06-05", 3, 10, 20)]}}


class WeatherTile(Tile):
    type = "weather"
    name = "Weather"
    description = ("Weather in a `city`, with a forecast if the tile is wider or higher; tap to choose the city. "
                   "`\"fahrenheit\": true` for °F. Data: [Open-Meteo.com](https://open-meteo.com/)")
    source = Weather
    options = {"city": "", "fahrenheit": False}
    presets = [{"w": 2}]

    def degrees(self, celsius):
        if celsius is None:
            return "–"
        return f"{round(celsius * 1.8 + 32 if self.option('fahrenheit') else celsius)}°"

    def paint(self, cr, W, H):
        city = self.option("city")
        place, report = self.data.places.get(city), self.data.reports.get(city)
        if report and time.time() - report["time"] > OUTDATED:
            report = None
        name, icon = describe(report["code"], report["day"]) if report else ("", "weather-clear")
        self.header(cr, W, "mark-location", self.cfg.get("label") or (place or {}).get("name") or city or self.name)
        if not report:
            value, sub = ("–", "Tap to set the city") if not city else \
                ("–", "City not found, tap to change") if city in self.data.places and not place else \
                ("–", "No connection") if city in self.data.failed else ("…", "")
            self.big_value(cr, W, H, value, sub)
            return
        days = report["days"]
        if W >= 500:  # forecast on the right
            self.now(cr, 0, W * 0.42, H, report, name, icon)
            self.forecast(cr, W * 0.42, 0, W * 0.58 - 12, H, days[1:5])
        elif H >= 400:  # forecast below
            self.now(cr, 0, W, H * 0.55, report, name, icon)
            self.forecast(cr, 6, H * 0.5, W - 12, H * 0.5, days[1:4])
        else:
            self.now(cr, 0, W, H, report, name, icon)

    def now(self, cr, x, W, H, report, name, icon):
        size = min(84, W * 0.3)
        draw_mono(cr, icon, x + W * 0.27 - size / 2, H / 2 + 8 - size / 2, size, theme.ACCENT)
        text(cr, self.degrees(report["temp"]), x + W * 0.68, H / 2 + 28, min(60, W * 0.21), theme.FG, bold=True)
        _date, _code, low, high = report["days"][0]
        text(cr, f"{name}  ·  {self.degrees(low)} / {self.degrees(high)}", x + W / 2, H - 22, 18, theme.DIM,
             max_w=W - 20)

    def forecast(self, cr, x, y, W, H, days):
        """One column per day: weekday, icon, highest and lowest temperature."""
        column = W / max(len(days), 1)
        for i, (date, code, low, high) in enumerate(days):
            cx = x + column * (i + 0.5)
            text(cr, DAYS[datetime.date.fromisoformat(date).weekday()], cx, y + H / 2 - 52, 18, theme.DIM)
            draw_mono(cr, describe(code)[1], cx - 24, y + H / 2 - 38, 48)
            text(cr, self.degrees(high), cx, y + H / 2 + 42, 24, theme.FG, bold=True)
            text(cr, self.degrees(low), cx, y + H / 2 + 70, 19, theme.DIM)

    def on_tap(self, fx):
        self.app.show_keyboard("City", self.option("city"), lambda city: self.set_option("city", city))
