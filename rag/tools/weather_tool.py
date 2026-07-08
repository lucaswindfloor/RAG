from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote, urlencode
from urllib.request import urlopen

from rag.tool_result import tool_error, tool_success


WEATHER_CODE_MAP = {
    0: "晴朗",
    1: "基本晴",
    2: "局部多云",
    3: "阴天",
    45: "有雾",
    48: "雾凇",
    51: "小毛毛雨",
    53: "毛毛雨",
    55: "强毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    80: "阵雨",
    81: "较强阵雨",
    82: "强阵雨",
    95: "雷暴",
    96: "雷暴夹小冰雹",
    99: "雷暴夹大冰雹",
}

WEATHER_TEXT_MAP = {
    "sunny": "晴朗",
    "clear": "晴朗",
    "partly cloudy": "局部多云",
    "cloudy": "多云",
    "overcast": "阴天",
    "mist": "有雾",
    "fog": "有雾",
    "patchy rain nearby": "附近有零星降雨",
    "patchy light rain": "零星小雨",
    "light rain": "小雨",
    "moderate rain": "中雨",
    "heavy rain": "大雨",
    "thundery outbreaks nearby": "附近可能有雷暴",
    "thunderstorm": "雷暴",
    "smoky haze": "轻度霾",
    "haze": "轻雾霾",
}


def _http_get_json(url: str) -> dict[str, Any]:
    with urlopen(url, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))


def _to_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _translate_weather_text(text: str | None) -> str:
    if not text:
        return "未知天气"
    normalized = " ".join(text.strip().lower().split())
    if normalized in WEATHER_TEXT_MAP:
        return WEATHER_TEXT_MAP[normalized]
    for key, translated in WEATHER_TEXT_MAP.items():
        if key in normalized:
            return translated
    return text.strip()


def _build_suggestions(
    temperature_c: float | None,
    feels_like_c: float | None,
    precipitation: float | None,
    humidity: float | None,
    weather_text: str,
) -> dict[str, str]:
    if temperature_c is None:
        clothing = "建议按当地实时体感灵活增减衣物。"
    elif temperature_c >= 32:
        clothing = "建议穿轻薄短袖或速干衣，尽量选择透气面料。"
    elif temperature_c >= 26:
        clothing = "建议穿短袖或轻薄夏装，长时间在空调房可备薄外套。"
    elif temperature_c >= 20:
        clothing = "建议穿短袖或薄长袖，早晚可加一件薄外套。"
    elif temperature_c >= 12:
        clothing = "建议穿长袖加外套，注意早晚温差。"
    else:
        clothing = "建议做好保暖，穿厚外套或叠穿。"

    if precipitation and precipitation > 0:
        outing = "外出建议带伞，路面可能偏湿，注意防滑。"
    elif "雨" in weather_text:
        outing = "天气可能有降雨，外出建议带伞。"
    else:
        outing = "外出条件正常，注意根据温度和体感安排出行。"

    comfort_parts = []
    if feels_like_c is not None and temperature_c is not None and feels_like_c - temperature_c >= 3:
        comfort_parts.append("体感明显偏热")
    if humidity is not None and humidity >= 80:
        comfort_parts.append("空气偏湿，可能有些闷")
    if not comfort_parts:
        comfort_parts.append("体感整体较正常")

    return {
        "clothing": clothing,
        "outing": outing,
        "comfort": "，".join(comfort_parts),
    }


def _enrich_weather_data(data: dict[str, Any]) -> dict[str, Any]:
    current = data["current"]
    temperature_c = _to_float(current.get("temperature_c"))
    feels_like_c = _to_float(current.get("feels_like_c"))
    humidity = _to_float(current.get("humidity"))
    precipitation = _to_float(current.get("precipitation"))
    weather_text_cn = _translate_weather_text(current.get("weather_text"))

    current["temperature_c"] = temperature_c
    current["feels_like_c"] = feels_like_c
    current["humidity"] = humidity
    current["precipitation"] = precipitation
    current["wind_speed_kmh"] = _to_float(current.get("wind_speed_kmh"))
    current["weather_text_en"] = current.get("weather_text")
    current["weather_text"] = weather_text_cn
    data["suggestions"] = _build_suggestions(
        temperature_c=temperature_c,
        feels_like_c=feels_like_c,
        precipitation=precipitation,
        humidity=humidity,
        weather_text=weather_text_cn,
    )
    return data


def _build_wttr_data(city: str, result: dict[str, Any]) -> dict[str, Any]:
    current = (result.get("current_condition") or [{}])[0]
    description_items = current.get("lang_zh")
    if not description_items:
        for key, value in current.items():
            if key.startswith("lang_") and value:
                description_items = value
                break
    description_items = description_items or current.get("weatherDesc") or [{}]
    weather_text = description_items[0].get("value", "未知天气")
    return _enrich_weather_data(
        {
            "city": city,
            "country": None,
            "latitude": None,
            "longitude": None,
            "timezone": None,
            "current": {
                "time": current.get("localObsDateTime"),
                "temperature_c": current.get("temp_C"),
                "feels_like_c": current.get("FeelsLikeC"),
                "humidity": current.get("humidity"),
                "precipitation": current.get("precipMM"),
                "wind_speed_kmh": current.get("windspeedKmph"),
                "weather_code": current.get("weatherCode"),
                "weather_text": weather_text,
            },
        }
    )


def _build_open_meteo_data(location: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    current = result.get("current", {})
    return _enrich_weather_data(
        {
            "city": location.get("name"),
            "country": location.get("country"),
            "latitude": location.get("latitude"),
            "longitude": location.get("longitude"),
            "timezone": result.get("timezone"),
            "current": {
                "time": current.get("time"),
                "temperature_c": current.get("temperature_2m"),
                "feels_like_c": current.get("apparent_temperature"),
                "humidity": current.get("relative_humidity_2m"),
                "precipitation": current.get("precipitation"),
                "wind_speed_kmh": current.get("wind_speed_10m"),
                "weather_code": current.get("weather_code"),
                "weather_text": WEATHER_CODE_MAP.get(current.get("weather_code"), "未知天气"),
            },
        }
    )


class WeatherTool:
    def weather_query(self, city: str) -> dict[str, Any]:
        input_data = {"city": city}
        city = city.strip()

        if not city:
            return tool_error("weather_query", input_data, "城市名不能为空")

        try:
            wttr_url = f"https://wttr.in/{quote(city)}?format=j1&lang=zh"
            wttr_result = _http_get_json(wttr_url)
            data = _build_wttr_data(city, wttr_result)
            return tool_success(
                "weather_query",
                input_data,
                data=data,
                raw={"provider": "wttr.in", "response": wttr_result},
            )
        except Exception as wttr_exc:
            wttr_error = str(wttr_exc)

        try:
            geo_params = urlencode(
                {
                    "name": city,
                    "count": 1,
                    "language": "zh",
                    "format": "json",
                }
            )
            geo_url = f"https://geocoding-api.open-meteo.com/v1/search?{geo_params}"
            geo_result = _http_get_json(geo_url)
            locations = geo_result.get("results") or []
            if not locations:
                return tool_error("weather_query", input_data, f"未找到城市：{city}", raw=geo_result)

            location = locations[0]
            weather_params = urlencode(
                {
                    "latitude": location["latitude"],
                    "longitude": location["longitude"],
                    "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,wind_speed_10m",
                    "timezone": "auto",
                }
            )
            weather_url = f"https://api.open-meteo.com/v1/forecast?{weather_params}"
            weather_result = _http_get_json(weather_url)
            data = _build_open_meteo_data(location, weather_result)
            raw = {
                "provider": "open-meteo",
                "geocoding": geo_result,
                "forecast": weather_result,
            }
            return tool_success("weather_query", input_data, data=data, raw=raw)
        except Exception as exc:
            return tool_error(
                "weather_query",
                input_data,
                f"wttr.in 失败：{wttr_error}；open-meteo 失败：{exc}",
            )
