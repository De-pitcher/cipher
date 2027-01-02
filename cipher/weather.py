"""Weather from Open-Meteo. It needs no key, and only the city's name is sent."""

import httpx

SKY = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog", 51: "light drizzle", 53: "drizzle",
       55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 71: "light snow", 73: "snow", 75: "heavy snow",
       80: "light showers", 81: "showers", 82: "violent showers", 95: "thunderstorm", 96: "thunderstorm with hail",
       99: "thunderstorm with hail"}


def get_weather(city):
    """The weather now and for the next three days.

    city: The city's name. Ask the user if you don't know it.
    """
    try:
        with httpx.Client(timeout=6) as web:
            places = web.get("https://geocoding-api.open-meteo.com/v1/search",
                             params={"name": str(city)[:80], "count": 1}).raise_for_status().json().get("results")
            if not places:
                return f"No city called {city} was found."
            place = places[0]
            data = web.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto", "forecast_days": 4,
                "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            }).raise_for_status().json()
        now, days = data["current"], data["daily"]
        lines = [f"{place['name']}, {place.get('country', '')} now: {SKY.get(now['weather_code'], 'mixed')}, "
                 f"{now['temperature_2m']}°C, feels like {now['apparent_temperature']}°C, wind {now['wind_speed_10m']} km/h"]
        for i, day in enumerate(days["time"]):
            lines.append(f"{day}: {SKY.get(days['weather_code'][i], 'mixed')}, {days['temperature_2m_min'][i]} to "
                         f"{days['temperature_2m_max'][i]}°C, {days['precipitation_probability_max'][i]}% chance of rain")
        return "\n".join(lines)
    except (httpx.HTTPError, KeyError, ValueError, IndexError):
        return "The weather service can't be reached."
