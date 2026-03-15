from __future__ import annotations

import os
import time
from datetime import datetime
from typing import Callable, Dict, List, Optional

import requests
from dotenv import load_dotenv

from models import (
    DestinationSearchData,
    PlaceResult,
    SeasonalContext,
    TripRequest,
)

load_dotenv()
SERPER_API_KEY = os.getenv("SERPER_API_KEY")


# ─────────────────────────────────────────────
# SECTION 1: QUERY BUILDER FUNCTIONS
# ─────────────────────────────────────────────

def build_attractions_query(trip: TripRequest) -> str:
    """Builds the attractions search query."""
    query = f"best places to visit in {trip.destination}"

    budget_modifiers = {
        "budget": " free and cheap attractions",
        "mid-range": " top tourist attractions",
        "luxury": " luxury experiences and exclusive attractions",
    }
    query += budget_modifiers.get(trip.budget_level, "")

    style_modifiers = {
        "packed": " complete guide maximum sightseeing",
        "relaxed": " slow travel highlights",
    }
    query += style_modifiers.get(trip.travel_style, "")

    return query


def build_restaurants_query(trip: TripRequest) -> str:
    """Builds the restaurants search query."""
    query = f"best food and restaurants in {trip.destination}"

    budget_modifiers = {
        "budget": " cheap eats street food local restaurants",
        "mid-range": " popular local restaurants must try dishes",
        "luxury": " fine dining Michelin star best restaurants",
    }
    query += budget_modifiers.get(trip.budget_level, "")

    return query


def build_hidden_gems_query(trip: TripRequest) -> str:
    """Builds the hidden gems search query."""
    return (
        f"hidden gems and lesser known places in {trip.destination} "
        "off the beaten path local secrets"
    )


def build_tips_query(trip: TripRequest) -> str:
    """Builds the practical tips search query."""
    return (
        f"travel tips for {trip.destination} transport getting around "
        "currency visa tourist advice"
    )


def build_seasonal_query(trip: TripRequest) -> Optional[str]:
    """Builds the seasonal context query. Returns None if no start_date."""
    if trip.start_date is None:
        return None
    month = trip.month_name
    return (
        f"{trip.destination} in {month} weather what to expect "
        "festivals events travel tips"
    )


def build_all_queries(trip: TripRequest) -> Dict[str, Optional[str]]:
    """Returns all query strings keyed by category."""
    return {
        "attractions": build_attractions_query(trip),
        "restaurants": build_restaurants_query(trip),
        "hidden_gems": build_hidden_gems_query(trip),
        "tips": build_tips_query(trip),
        "seasonal": build_seasonal_query(trip),
    }


# ─────────────────────────────────────────────
# SECTION 2: RAW API CALL
# ─────────────────────────────────────────────

def serper_search(
    query: str,
    num_results: int = 8,
    retries: int = 3,
    backoff: float = 1.5,
) -> dict:
    """Fires a single POST request to the Serper API."""
    if not SERPER_API_KEY:
        raise EnvironmentError("SERPER_API_KEY not found in .env file.")
    url = "https://google.serper.dev/search"
    headers = {
        "X-API-KEY": SERPER_API_KEY,
        "Content-Type": "application/json",
    }
    payload = {"q": query, "num": num_results}

    attempt = 0
    current_backoff = backoff
    while True:
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=10)
        except requests.exceptions.Timeout:
            raise RuntimeError("Request timed out")
        except requests.exceptions.ConnectionError:
            raise RuntimeError("Connection failed. Check your internet connection.")

        if response.status_code == 200:
            return response.json()
        elif response.status_code == 429:
            if attempt >= retries:
                raise RuntimeError("Rate limit exceeded")
            time.sleep(current_backoff)
            current_backoff *= 2
            attempt += 1
        else:
            raise RuntimeError(
                f"Request failed with status {response.status_code}: {response.text}"
            )


# ─────────────────────────────────────────────
# SECTION 3: RESPONSE PARSERS
# ─────────────────────────────────────────────

def parse_places(
    raw: dict,
    category: str,
    max_results: int = 5,
) -> List[PlaceResult]:
    """Parses organic search results into PlaceResult objects."""
    try:
        organic = raw.get("organic", [])
        results = []
        for index, result in enumerate(organic[:max_results]):
            name = result.get("title", "")
            snippet = result.get("snippet", "")
            source_url = result.get("link", None)

            name = name.strip()
            snippet = snippet.strip()

            if not name:
                continue

            # Strip trailing site suffixes
            if " - " in name:
                name = name.split(" - ")[0].strip()
            if " | " in name:
                name = name.split(" | ")[0].strip()

            description = snippet[:200] if len(snippet) > 200 else snippet

            relevance_score = max(1.0, 5.0 - (index * 0.5))

            results.append(PlaceResult(
                name=name,
                description=description,
                category=category,
                snippet=snippet,
                source_url=source_url,
                relevance_score=relevance_score,
            ))

        return results
    except Exception as e:
        print(f"parse_places error: {e}")
        return []


def parse_tips(raw: dict, max_tips: int = 8) -> List[str]:
    """Collects short actionable tip strings from search results."""
    try:
        tips = []
        tips_lower = []

        # 1. answerBox
        answer_box = raw.get("answerBox", {})
        answer = answer_box.get("answer", "") if isinstance(answer_box, dict) else ""
        if answer and 20 <= len(answer) <= 200:
            tips.append(answer)
            tips_lower.append(answer.lower())

        # 2. knowledgeGraph
        kg = raw.get("knowledgeGraph", {})
        kg_desc = kg.get("description", "") if isinstance(kg, dict) else ""
        if kg_desc and 20 <= len(kg_desc) <= 200:
            if kg_desc.lower() not in tips_lower:
                tips.append(kg_desc)
                tips_lower.append(kg_desc.lower())

        # 3. organic snippets
        if len(tips) < max_tips:
            for result in raw.get("organic", []):
                snippet = result.get("snippet", "")
                sentences = snippet.split(". ")
                for sentence in sentences:
                    sentence = sentence.strip()
                    if 25 <= len(sentence) <= 150:
                        if sentence.lower() not in tips_lower:
                            tips.append(sentence)
                            tips_lower.append(sentence.lower())
                    if len(tips) >= max_tips:
                        break
                if len(tips) >= max_tips:
                    break

        return tips[:max_tips]
    except Exception as e:
        print(f"parse_tips error: {e}")
        return []


def parse_seasonal(raw: dict) -> SeasonalContext:
    """Builds SeasonalContext from a seasonal search result."""
    try:
        weather_keywords = [
            "weather", "temperature", "climate", "°c", "°f",
            "humid", "rainfall", "sunny", "dry", "warm", "cold",
        ]
        season_keywords = [
            "best time", "season", "peak", "crowd", "festival",
            "cherry blossom", "monsoon", "holiday",
        ]
        event_keywords = [
            "festival", "event", "celebration", "parade",
            "carnival", "fair", "exhibition", "concert",
        ]
        advisory_keywords = [
            "typhoon", "monsoon", "avoid", "warning", "advisory",
            "crowded", "peak season", "book in advance",
            "sold out", "busy", "rainy season",
        ]

        all_snippets = [
            r.get("snippet", "") for r in raw.get("organic", [])
        ]

        # weather_summary
        weather_summary = "Weather information not available."
        for snippet in all_snippets:
            if any(kw in snippet.lower() for kw in weather_keywords):
                weather_summary = snippet[:200]
                break

        # best_time_notes
        best_time_notes = ""
        for snippet in all_snippets:
            if any(kw in snippet.lower() for kw in season_keywords):
                best_time_notes = snippet[:200]
                break

        # events
        events: List[str] = []
        events_lower: List[str] = []
        for snippet in all_snippets:
            for sentence in snippet.split(". "):
                sentence = sentence.strip()
                if (
                    20 <= len(sentence) <= 150
                    and any(kw in sentence.lower() for kw in event_keywords)
                    and sentence.lower() not in events_lower
                ):
                    events.append(sentence)
                    events_lower.append(sentence.lower())
                if len(events) >= 5:
                    break
            if len(events) >= 5:
                break

        # travel_advisories
        advisories: List[str] = []
        advisories_lower: List[str] = []
        for snippet in all_snippets:
            for sentence in snippet.split(". "):
                sentence = sentence.strip()
                if (
                    20 <= len(sentence) <= 150
                    and any(kw in sentence.lower() for kw in advisory_keywords)
                    and sentence.lower() not in advisories_lower
                ):
                    advisories.append(sentence)
                    advisories_lower.append(sentence.lower())
                if len(advisories) >= 3:
                    break
            if len(advisories) >= 3:
                break

        return SeasonalContext(
            weather_summary=weather_summary,
            best_time_notes=best_time_notes,
            events=events,
            travel_advisories=advisories,
        )
    except Exception as e:
        print(f"parse_seasonal error: {e}")
        return SeasonalContext()


# ─────────────────────────────────────────────
# SECTION 4: MAIN ORCHESTRATOR
# ─────────────────────────────────────────────

def gather_search_data(
    trip: TripRequest,
    on_progress: Optional[Callable] = None,
) -> DestinationSearchData:
    """Orchestrates all searches for a given TripRequest."""
    queries = build_all_queries(trip)

    top_attractions: List[PlaceResult] = []
    restaurants: List[PlaceResult] = []
    hidden_gems: List[PlaceResult] = []
    practical_tips: List[str] = []
    seasonal_context: Optional[SeasonalContext] = None
    raw_query_log: List[str] = []

    progress_messages = {
        "attractions": f"Searching attractions in {trip.destination}...",
        "restaurants": "Finding best restaurants...",
        "hidden_gems": "Discovering hidden gems...",
        "tips": "Gathering practical travel tips...",
        "seasonal": f"Checking {trip.month_name} conditions...",
    }

    for key in ["attractions", "restaurants", "hidden_gems", "tips", "seasonal"]:
        query = queries[key]
        if query is None:
            continue

        if on_progress is not None:
            on_progress(progress_messages[key])

        try:
            raw = serper_search(query)
            raw_query_log.append(query)

            if key == "attractions":
                top_attractions = parse_places(raw, "attraction")
            elif key == "restaurants":
                restaurants = parse_places(raw, "restaurant")
            elif key == "hidden_gems":
                hidden_gems = parse_places(raw, "hidden_gem")
            elif key == "tips":
                practical_tips = parse_tips(raw)
            elif key == "seasonal":
                seasonal_context = parse_seasonal(raw)

        except RuntimeError as e:
            if "Rate limit exceeded" in str(e):
                raise
            print(f"Search error for '{key}': {e}")
            continue

    return DestinationSearchData(
        destination=trip.destination,
        num_days=trip.num_days,
        travel_style=trip.travel_style,
        budget_level=trip.budget_level,
        top_attractions=top_attractions,
        restaurants=restaurants,
        hidden_gems=hidden_gems,
        practical_tips=practical_tips,
        seasonal_context=seasonal_context,
        search_timestamp=datetime.now(),
        raw_query_log=raw_query_log,
    )
