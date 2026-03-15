from __future__ import annotations

import os
from datetime import date

from dotenv import load_dotenv

load_dotenv(dotenv_path=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
SERPER_API_KEY = os.getenv("SERPER_API_KEY")

from models import (
    DestinationSearchData,
    PlaceResult,
    TripRequest,
)
from pipeline import PipelineResult, run_pipeline, save_itinerary


# ─────────────────────────────────────────────
# TEST 1: test_pipeline_invalid_destination
# ─────────────────────────────────────────────

def test_pipeline_invalid_destination():
    result = run_pipeline(destination="", num_days=3)
    if result.success:
        return "FAIL: expected success=False for empty destination"
    if "Invalid trip details" not in result.error_message:
        return f"FAIL: expected 'Invalid trip details' in error, got: {result.error_message}"
    if result.itinerary is not None:
        return "FAIL: expected itinerary to be None"
    return None


# ─────────────────────────────────────────────
# TEST 2: test_pipeline_invalid_days
# ─────────────────────────────────────────────

def test_pipeline_invalid_days():
    result = run_pipeline(destination="Rome", num_days=0)
    if result.success:
        return "FAIL: expected success=False for num_days=0"
    if result.itinerary is not None:
        return "FAIL: expected itinerary to be None"
    return None


# ─────────────────────────────────────────────
# TEST 3: test_pipeline_result_summary_failure
# ─────────────────────────────────────────────

def test_pipeline_result_summary_failure():
    r = PipelineResult(success=False, error_message="Test error")
    if "\u2717" not in r.summary:
        return f"FAIL: expected cross mark in summary, got: {r.summary}"
    if "Test error" not in r.summary:
        return f"FAIL: expected 'Test error' in summary, got: {r.summary}"
    return None


# ─────────────────────────────────────────────
# TEST 4: test_pipeline_result_summary_success
# ─────────────────────────────────────────────

def test_pipeline_result_summary_success():
    trip = TripRequest(destination="Paris, France", num_days=3)
    mock_search_data = DestinationSearchData(
        destination="Paris, France",
        num_days=3,
        travel_style="balanced",
        budget_level="mid-range",
        top_attractions=[
            PlaceResult(
                name="Eiffel Tower",
                description="Iconic tower",
                category="attraction",
                snippet="Must see",
            ),
            PlaceResult(
                name="Louvre Museum",
                description="World-famous museum",
                category="attraction",
                snippet="Art lovers",
            ),
        ],
        restaurants=[
            PlaceResult(
                name="Le Bouillon",
                description="Classic French bistro",
                category="restaurant",
                snippet="Great food",
            ),
        ],
        hidden_gems=[
            PlaceResult(
                name="Canal Saint-Martin",
                description="Charming canal area",
                category="hidden_gem",
                snippet="Local favourite",
            ),
        ],
    )
    r = PipelineResult(
        success=True,
        trip=trip,
        search_data=mock_search_data,
        total_duration_seconds=12.5,
    )
    if "\u2713" not in r.summary:
        return f"FAIL: expected check mark in summary, got: {r.summary}"
    if "Paris, France" not in r.summary:
        return f"FAIL: expected 'Paris, France' in summary, got: {r.summary}"
    if "4" not in r.summary:
        return f"FAIL: expected '4' (total_places_found) in summary, got: {r.summary}"
    if "12.5s" not in r.summary:
        return f"FAIL: expected '12.5s' in summary, got: {r.summary}"
    return None


# ─────────────────────────────────────────────
# TEST 5: test_live_pipeline_short
# ─────────────────────────────────────────────

def test_live_pipeline_short():
    if not ANTHROPIC_API_KEY or not SERPER_API_KEY:
        print("SKIP  test_live_pipeline_short — missing API key(s)")
        return "SKIP"

    result = run_pipeline(
        destination="Singapore",
        num_days=2,
        travel_style="packed",
        budget_level="mid-range",
        on_progress=print,
    )

    if not result.success:
        return f"FAIL: pipeline failed: {result.error_message}"
    if result.itinerary is None:
        return "FAIL: itinerary is None"
    if len(result.itinerary.days) != 2:
        return f"FAIL: expected 2 days, got {len(result.itinerary.days)}"
    if result.search_duration_seconds <= 0:
        return f"FAIL: search_duration_seconds should be > 0, got {result.search_duration_seconds}"
    if result.generation_duration_seconds <= 0:
        return f"FAIL: generation_duration_seconds should be > 0, got {result.generation_duration_seconds}"
    if result.total_places_found <= 0:
        return f"FAIL: total_places_found should be > 0, got {result.total_places_found}"
    if not result.summary.startswith("\u2713"):
        return f"FAIL: summary should start with check mark, got: {result.summary}"

    # Store result for test 6
    test_live_pipeline_short._result = result
    return None


test_live_pipeline_short._result = None


# ─────────────────────────────────────────────
# TEST 6: test_save_itinerary
# ─────────────────────────────────────────────

def test_save_itinerary():
    if not ANTHROPIC_API_KEY or not SERPER_API_KEY:
        print("SKIP  test_save_itinerary — missing API key(s)")
        return "SKIP"

    result = test_live_pipeline_short._result
    if result is None or not result.success:
        print("SKIP  test_save_itinerary — no successful pipeline result from test 5")
        return "SKIP"

    md_path, json_path = save_itinerary(result, output_dir=".")

    try:
        if not md_path.endswith(".md"):
            return f"FAIL: md_path should end with .md, got: {md_path}"
        if not json_path.endswith(".json"):
            return f"FAIL: json_path should end with .json, got: {json_path}"
        if not os.path.exists(md_path):
            return f"FAIL: markdown file does not exist: {md_path}"
        if not os.path.exists(json_path):
            return f"FAIL: json file does not exist: {json_path}"

        with open(md_path, "r", encoding="utf-8") as f:
            md_content = f.read()
        if "Singapore" not in md_content:
            return "FAIL: markdown file does not contain 'Singapore'"

        with open(json_path, "r", encoding="utf-8") as f:
            json_content = f.read()
        if '"overview"' not in json_content:
            return "FAIL: json file does not contain '\"overview\"'"

        return None
    finally:
        # Clean up
        if os.path.exists(md_path):
            os.remove(md_path)
        if os.path.exists(json_path):
            os.remove(json_path)


# ─────────────────────────────────────────────
# RUNNER
# ─────────────────────────────────────────────

if __name__ == "__main__":
    tests = [
        test_pipeline_invalid_destination,
        test_pipeline_invalid_days,
        test_pipeline_result_summary_failure,
        test_pipeline_result_summary_success,
        test_live_pipeline_short,
        test_save_itinerary,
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
