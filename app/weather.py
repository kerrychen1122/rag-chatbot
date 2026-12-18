"""Taiwan weather forecast for the 22 counties/cities, from Open-Meteo (free, no API key).

Only the county's coordinates are sent; no user data leaves the machine.
"""

from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request
from datetime import date

log = logging.getLogger("weather")

API_URL = "https://api.open-meteo.com/v1/forecast"
SOURCE_NAME = "Open-Meteo"
MAX_DAYS = 7

# County / city seat coordinates (latitude, longitude).
COUNTIES: dict[str, tuple[float, float]] = {
    "臺北市": (25.0375, 121.5637),
    "新北市": (25.0120, 121.4657),
    "基隆市": (25.1276, 121.7392),
    "桃園市": (24.9937, 121.3010),
    "新竹市": (24.8138, 120.9675),
    "新竹縣": (24.8387, 121.0177),
    "苗栗縣": (24.5602, 120.8214),
    "臺中市": (24.1477, 120.6736),
    "彰化縣": (24.0518, 120.5161),
    "南投縣": (23.9609, 120.9719),
    "雲林縣": (23.7092, 120.4313),
    "嘉義市": (23.4801, 120.4491),
    "嘉義縣": (23.4518, 120.2555),
    "臺南市": (22.9999, 120.2270),
    "高雄市": (22.6273, 120.3014),
    "屏東縣": (22.5519, 120.5487),
    "宜蘭縣": (24.7021, 121.7378),
    "花蓮縣": (23.9872, 121.6015),
    "臺東縣": (22.7583, 121.1444),
    "澎湖縣": (23.5711, 119.5793),
    "金門縣": (24.4321, 118.3171),
    "連江縣": (26.1608, 119.9497),
}

# WMO weather codes used by Open-Meteo.
WEATHER_CODES = {
    0: "晴天", 1: "大致晴朗", 2: "多雲", 3: "陰天",
    45: "有霧", 48: "有霧（霧淞）",
    51: "毛毛雨", 53: "毛毛雨", 55: "較強的毛毛雨", 56: "凍毛毛雨", 57: "凍毛毛雨",
    61: "小雨", 63: "中雨", 65: "大雨", 66: "凍雨", 67: "凍雨",
    71: "小雪", 73: "中雪", 75: "大雪", 77: "霰",
    80: "短暫陣雨", 81: "陣雨", 82: "強陣雨", 85: "陣雪", 86: "強陣雪",
    95: "雷雨", 96: "雷雨伴隨冰雹", 99: "強雷雨伴隨冰雹",
}
WEEKDAYS = "一二三四五六日"


class WeatherError(Exception):
    pass


def resolve_county(name: str) -> str | None:
    """Accept 台北 / 台北市 / 臺北 / Taipei-style Chinese names and return the official name."""
    name = (name or "").strip().replace("台", "臺")
    if name in COUNTIES:
        return name
    for county in COUNTIES:
        if county[:-1] == name or county.startswith(name):
            return county
    return None


def forecast(county: str, days: int = MAX_DAYS) -> dict:
    official = resolve_county(county)
    if not official:
        raise WeatherError(f"找不到「{county}」，請使用台灣 22 個縣市的名稱。")
    days = max(1, min(int(days or MAX_DAYS), MAX_DAYS))
    lat, lon = COUNTIES[official]
    params = {
        "latitude": lat,
        "longitude": lon,
        "timezone": "Asia/Taipei",
        "forecast_days": days,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
    }
    try:
        url = f"{API_URL}?{urllib.parse.urlencode(params)}"
        with urllib.request.urlopen(url, timeout=10) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        log.warning("weather request failed: %s", type(exc).__name__)
        raise WeatherError("天氣服務暫時無法連線，請稍後再試。") from exc

    current = data.get("current", {})
    daily = data.get("daily", {})
    result_days = []
    for i, day in enumerate(daily.get("time", [])):
        d = date.fromisoformat(day)
        result_days.append({
            "date": f"{d.month}月{d.day}日（星期{WEEKDAYS[d.weekday()]}）",
            "weather": WEATHER_CODES.get(daily["weather_code"][i], "未知"),
            "max_temp_c": daily["temperature_2m_max"][i],
            "min_temp_c": daily["temperature_2m_min"][i],
            "rain_chance_percent": daily["precipitation_probability_max"][i],
        })
    return {
        "county": official,
        "now": {
            "temperature_c": current.get("temperature_2m"),
            "feels_like_c": current.get("apparent_temperature"),
            "humidity_percent": current.get("relative_humidity_2m"),
            "weather": WEATHER_CODES.get(current.get("weather_code"), "未知"),
        },
        "daily": result_days,
        "source": SOURCE_NAME,
    }
