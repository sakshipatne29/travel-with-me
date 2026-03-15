import os
from datetime import date

from dotenv import load_dotenv

load_dotenv()
SERPER_API_KEY = os.getenv("SERPER_API_KEY")

from models import SeasonalContext, DestinationSearchData, TripRequest
from search import (
    build_all_queries,
    build_attractions_query,
    gather_search_data,
    parse_places,
    parse_seasonal,
    parse_tips,
)


def test_query_builder():
    trip = TripRequest(
        destination="Kyoto, Japan",
        num_days=5,
        budget_level="mid-range",
        travel_style="balanced",
    )
    queries = build_all_queries(trip)

    assert "attractions" in queries and "Kyoto" in queries["attractions"], \
        "attractions query missing or lacks destination"
    assert "restaurants" in queries and "Kyoto" in queries["restaurants"], \
        "restaurants query missing or lacks destination"
    assert "hidden_gems" in queries and "Kyoto" in queries["hidden_gems"], \
        "hidden_gems query missing or lacks destination"
    assert "tips" in queries and "Kyoto" in queries["tips"], \
        "tips query missing or lacks destination"
    assert queries["seasonal"] is None, \
        "seasonal should be None when no start_date"


def test_query_builder_with_dates():
    trip = TripRequest(
        destination="Bangkok",
        num_days=7,
        budget_level="budget",
        travel_style="packed",
        start_date=date(2026, 12, 20),
        end_date=date(2026, 12, 26),
    )
    queries = build_all_queries(trip)

    assert queries["seasonal"] is not None, "seasonal should not be None when start_date set"
    assert "December" in queries["seasonal"], "seasonal query should contain month name"
    assert "Bangkok" in queries["seasonal"], "seasonal query should contain destination"

    attractions_lower = queries["attractions"].lower()
    assert "budget" in attractions_lower or "cheap" in attractions_lower, \
        "attractions query should reflect budget level"
    assert "maximum" in attractions_lower or "complete" in attractions_lower, \
        "attractions query should reflect packed travel style"


def test_live_search_attractions():
    if not SERPER_API_KEY:
        print("SKIP  test_live_search_attractions — no API key")
        return "SKIP"

    trip = TripRequest(
        destination="Tokyo, Japan",
        num_days=3,
        budget_level="mid-range",
        travel_style="balanced",
    )
    result = gather_search_data(trip, on_progress=print)

    assert isinstance(result, DestinationSearchData), "result should be DestinationSearchData"
    assert len(result.top_attractions) > 0, "should have found attractions"
    assert len(result.restaurants) > 0, "should have found restaurants"
    assert len(result.raw_query_log) >= 4, "should have logged at least 4 queries"
    assert result.seasonal_context is None, "seasonal_context should be None (no dates)"
    assert result.total_places > 0, "total_places should be > 0"
    for place in result.top_attractions:
        assert place.name, f"attraction has empty name: {place}"

    # Store result for test_prompt_context_output
    test_live_search_attractions._result = result


def test_live_search_with_dates():
    if not SERPER_API_KEY:
        print("SKIP  test_live_search_with_dates — no API key")
        return "SKIP"

    trip = TripRequest(
        destination="Bali, Indonesia",
        num_days=5,
        budget_level="budget",
        travel_style="relaxed",
        start_date=date(2026, 7, 1),
        end_date=date(2026, 7, 5),
    )
    result = gather_search_data(trip)

    assert result.seasonal_context is not None, "seasonal_context should not be None"
    assert isinstance(result.seasonal_context, SeasonalContext), \
        "seasonal_context should be SeasonalContext instance"
    assert len(result.raw_query_log) == 5, \
        f"expected 5 queries logged, got {len(result.raw_query_log)}"


def test_prompt_context_output():
    if not SERPER_API_KEY:
        print("SKIP  test_prompt_context_output — no API key")
        return "SKIP"

    # Re-use cached result from test_live_search_attractions if available
    cached = getattr(test_live_search_attractions, "_result", None)
    if cached is None:
        trip = TripRequest(
            destination="Tokyo, Japan",
            num_days=3,
            budget_level="mid-range",
            travel_style="balanced",
        )
        cached = gather_search_data(trip)

    context = cached.to_prompt_context()

    assert "DESTINATION: Tokyo, Japan" in context, "missing DESTINATION line"
    assert "TOP ATTRACTIONS:" in context, "missing TOP ATTRACTIONS section"
    assert "RESTAURANTS & FOOD:" in context, "missing RESTAURANTS & FOOD section"
    assert "HIDDEN GEMS:" in context, "missing HIDDEN GEMS section"
    assert "PRACTICAL TIPS:" in context, "missing PRACTICAL TIPS section"
    assert len(context) > 200, "context too short — likely empty"

    print("\n" + "=" * 60)
    print("PROMPT CONTEXT OUTPUT:")
    print("=" * 60)
    print(context)
    print("=" * 60 + "\n")


def test_parser_resilience():
    result = parse_places({}, "attraction")
    assert result == [], f"parse_places({{}}) should return [], got {result}"

    result = parse_places({"organic": []}, "restaurant")
    assert result == [], f"parse_places with empty organic should return []"

    result = parse_tips({})
    assert result == [], f"parse_tips({{}}) should return [], got {result}"

    result = parse_seasonal({})
    assert isinstance(result, SeasonalContext), \
        f"parse_seasonal({{}}) should return SeasonalContext, got {type(result)}"


if __name__ == "__main__":
    tests = [
        test_query_builder,
        test_query_builder_with_dates,
        test_live_search_attractions,
        test_live_search_with_dates,
        test_prompt_context_output,
        test_parser_resilience,
    ]

    passed = 0
    skipped = 0
    total = len(tests)

    for test in tests:
        try:
            result = test()
            if result == "SKIP":
                skipped += 1
            else:
                print(f"PASS  {test.__name__}")
                passed += 1
        except Exception as e:
            print(f"FAIL  {test.__name__}: {e}")

    counted = passed + skipped
    print(f"\n{passed}/{total} tests passed" + (f" ({skipped} skipped)" if skipped else ""))
