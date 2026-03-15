from __future__ import annotations

import os
import sys
from datetime import date

from dotenv import load_dotenv

load_dotenv(dotenv_path=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
SERPER_API_KEY = os.getenv("SERPER_API_KEY")

from models import (
    DestinationSearchData,
    Itinerary,
    ItineraryActivity,
    ItineraryDay,
    PlaceResult,
    SeasonalContext,
    TripRequest,
)
from generator import (
    build_user_prompt,
    clean_place_name,
    parse_claude_response,
    generate_itinerary,
)


# ─────────────────────────────────────────────
# TEST 1: test_clean_place_name
# ─────────────────────────────────────────────

def test_clean_place_name():
    cases = [
        (
            "12 Best Restaurants in Tokyo: My Top Picks From 3 Trips (2026)",
            "12 Best Restaurants in Tokyo",
        ),
        (
            "Senso-ji Temple · 4.4. (9,810). Religious Sites",
            "Senso-ji Temple",
        ),
        (
            "Shinjuku Gyoen National Garden",
            "Shinjuku Gyoen National Garden",
        ),
        (
            "",
            "",
        ),
    ]

    for input_name, expected in cases:
        result = clean_place_name(input_name)
        if result != expected:
            return f"FAIL: clean_place_name({input_name!r}) == {result!r}, expected {expected!r}"

    return None


# ─────────────────────────────────────────────
# TEST 2: test_prompt_builder
# ─────────────────────────────────────────────

def test_prompt_builder():
    trip = TripRequest(
        destination="Kyoto, Japan",
        num_days=2,
        budget_level="mid-range",
        travel_style="balanced",
    )
    search_data = DestinationSearchData(
        destination="Kyoto, Japan",
        num_days=2,
        travel_style="balanced",
        budget_level="mid-range",
        top_attractions=[
            PlaceResult(
                name="Fushimi Inari Shrine",
                description="Famous shrine with thousands of torii gates",
                category="attraction",
                snippet="Must-visit shrine in Kyoto",
            )
        ],
    )

    prompt = build_user_prompt(trip, search_data)

    checks = [
        ("Kyoto, Japan", "Kyoto, Japan"),
        ("2", "the number 2"),
        ("balanced", "balanced"),
        ("mid-range", "mid-range"),
        ("Fushimi Inari", "Fushimi Inari"),
        ("JSON", "JSON"),
    ]

    for value, label in checks:
        if value not in prompt:
            return f"FAIL: '{label}' not found in prompt"

    return None


# ─────────────────────────────────────────────
# TEST 3: test_live_generation_short
# ─────────────────────────────────────────────

def test_live_generation_short():
    if not ANTHROPIC_API_KEY:
        print("SKIP  test_live_generation_short — no ANTHROPIC_API_KEY")
        return "SKIP"
    if not SERPER_API_KEY:
        print("SKIP  test_live_generation_short — no SERPER_API_KEY")
        return "SKIP"

    from search import gather_search_data

    trip = TripRequest(
        destination="Tokyo, Japan",
        num_days=2,
        budget_level="mid-range",
        travel_style="balanced",
    )

    search_data = gather_search_data(trip, on_progress=print)
    result = generate_itinerary(trip, search_data, on_progress=print)

    if not isinstance(result, Itinerary):
        return f"FAIL: result is not an Itinerary, got {type(result)}"
    if len(result.days) != 2:
        return f"FAIL: expected 2 days, got {len(result.days)}"
    if not result.overview:
        return "FAIL: overview is empty"

    for i, day in enumerate(result.days):
        expected_num = i + 1
        if day.day_number != expected_num:
            return f"FAIL: day {i} has day_number {day.day_number}, expected {expected_num}"
        if not day.theme:
            return f"FAIL: day {day.day_number} has no theme"
        for slot_name, activity in [
            ("morning", day.morning),
            ("afternoon", day.afternoon),
            ("evening", day.evening),
        ]:
            if activity is not None:
                if not isinstance(activity, ItineraryActivity):
                    return f"FAIL: day {day.day_number} {slot_name} is not ItineraryActivity"
                # Check for noisy place names
                noisy_patterns = ["·", "(2026)", "(2025)", "(2024)"]
                for pattern in noisy_patterns:
                    if pattern in activity.place_name:
                        return (
                            f"FAIL: place_name '{activity.place_name}' "
                            f"contains noisy pattern '{pattern}'"
                        )
                # Check for rating numbers like "4.6"
                import re
                if re.search(r'\b\d+\.\d+\b', activity.place_name):
                    return (
                        f"FAIL: place_name '{activity.place_name}' "
                        f"contains rating number"
                    )

    # Store result for test 4
    test_live_generation_short._result = result
    return None


test_live_generation_short._result = None


# ─────────────────────────────────────────────
# TEST 4: test_markdown_output
# ─────────────────────────────────────────────

def test_markdown_output():
    if not ANTHROPIC_API_KEY:
        print("SKIP  test_markdown_output — no ANTHROPIC_API_KEY")
        return "SKIP"

    result = test_live_generation_short._result
    if result is None:
        # Re-run if not available
        if not SERPER_API_KEY:
            print("SKIP  test_markdown_output — no SERPER_API_KEY")
            return "SKIP"
        from search import gather_search_data
        trip = TripRequest(
            destination="Tokyo, Japan",
            num_days=2,
            budget_level="mid-range",
            travel_style="balanced",
        )
        search_data = gather_search_data(trip)
        result = generate_itinerary(trip, search_data)

    md = result.to_markdown()

    checks = [
        ("# Tokyo, Japan", "# Tokyo, Japan"),
        ("## Day 1", "## Day 1"),
        ("## Day 2", "## Day 2"),
        ("**Morning**", "**Morning**"),
        ("**Evening**", "**Evening**"),
    ]

    for value, label in checks:
        if value not in md:
            return f"FAIL: '{label}' not found in markdown"

    if len(md) <= 500:
        return f"FAIL: markdown too short ({len(md)} chars), expected > 500"

    print("\n--- ITINERARY MARKDOWN ---")
    print(md)
    print("--- END MARKDOWN ---\n")

    return None


# ─────────────────────────────────────────────
# TEST 5: test_parse_resilience
# ─────────────────────────────────────────────

def test_parse_resilience():
    trip = TripRequest(destination="Rome", num_days=1)

    # Case 1: JSON wrapped in markdown fences
    raw = '```json\n{"overview": "test", "days": []}\n```'
    try:
        result = parse_claude_response(raw, trip)
        if not isinstance(result, Itinerary):
            return f"FAIL case1: result is not Itinerary, got {type(result)}"
        if len(result.days) != 1:
            return f"FAIL case1: expected 1 padded day, got {len(result.days)}"
    except Exception as e:
        return f"FAIL case1: unexpected exception: {e}"

    # Case 2: Completely invalid response
    raw2 = "Sorry, I cannot generate this itinerary."
    try:
        parse_claude_response(raw2, trip)
        return "FAIL case2: should have raised ValueError"
    except ValueError:
        pass  # expected
    except Exception as e:
        return f"FAIL case2: expected ValueError, got {type(e).__name__}: {e}"

    return None


# ─────────────────────────────────────────────
# RUNNER
# ─────────────────────────────────────────────

if __name__ == "__main__":
    tests = [
        test_clean_place_name,
        test_prompt_builder,
        test_live_generation_short,
        test_markdown_output,
        test_parse_resilience,
    ]

    passed = 0
    skipped = 0

    for test in tests:
        result = test()
        if result is None:
            print(f"PASS  {test.__name__}")
            passed += 1
        elif result == "SKIP":
            skipped += 1
        elif result.startswith("FAIL"):
            print(f"FAIL  {test.__name__}: {result}")
        else:
            print(f"PASS  {test.__name__}")
            passed += 1

    total = len(tests) - skipped
    print(f"\n{passed}/{total} tests passed" + (f" ({skipped} skipped)" if skipped else ""))
