from datetime import date

from models import (
    DestinationSearchData,
    Itinerary,
    ItineraryActivity,
    ItineraryDay,
    PlaceResult,
    TripRequest,
)


def test_trip_request_valid():
    t = TripRequest(destination="Tokyo, Japan", num_days=5)
    assert t.destination == "Tokyo, Japan"
    assert t.num_days == 5
    assert t.travel_style == "balanced"
    assert t.month_name is None


def test_trip_request_date_overrides_days():
    t = TripRequest(
        destination="Paris",
        num_days=3,
        start_date=date(2026, 6, 1),
        end_date=date(2026, 6, 7),
    )
    assert t.num_days == 7  # date range wins
    assert t.month_name == "June"


def test_trip_request_empty_destination():
    try:
        TripRequest(destination="   ", num_days=5)
        return "FAIL: should have raised ValueError"
    except ValueError:
        pass


def test_trip_request_numeric_destination():
    try:
        TripRequest(destination="12345", num_days=5)
        return "FAIL: should have raised ValueError"
    except ValueError:
        pass


def test_trip_request_invalid_days():
    try:
        TripRequest(destination="Rome", num_days=0)
        return "FAIL: should have raised ValueError"
    except ValueError:
        pass


def test_trip_request_end_before_start():
    try:
        TripRequest(
            destination="London",
            num_days=3,
            start_date=date(2026, 6, 10),
            end_date=date(2026, 6, 5),
        )
        return "FAIL: should have raised ValueError"
    except ValueError:
        pass


def test_place_result_valid():
    p = PlaceResult(
        name="Senso-ji Temple",
        description="Ancient Buddhist temple in Asakusa",
        category="attraction",
        snippet="One of Tokyo's most iconic landmarks...",
        relevance_score=4.5,
    )
    assert p.relevance_score == 4.5


def test_place_result_score_clamped():
    p = PlaceResult(
        name="Test Place",
        description="A place",
        category="restaurant",
        snippet="Great food",
        relevance_score=99.0,
    )
    assert p.relevance_score == 5.0


def test_destination_search_data_to_prompt_context():
    data = DestinationSearchData(
        destination="Kyoto",
        num_days=3,
        travel_style="relaxed",
        budget_level="mid-range",
        top_attractions=[
            PlaceResult(
                name="Fushimi Inari",
                description="Famous shrine with thousands of torii gates",
                category="attraction",
                snippet="Must-visit",
            )
        ],
    )
    context = data.to_prompt_context()
    assert "DESTINATION: Kyoto" in context
    assert "Fushimi Inari" in context
    assert "RESTAURANTS & FOOD: None found." in context


def test_itinerary_day_count_mismatch():
    trip = TripRequest(destination="Bali", num_days=3)
    days = [ItineraryDay(day_number=1)]  # only 1 day for a 3-day trip
    try:
        Itinerary(trip=trip, days=days)
        return "FAIL: should have raised ValueError"
    except ValueError:
        pass


def test_itinerary_to_markdown():
    trip = TripRequest(destination="Bali", num_days=1)
    day = ItineraryDay(
        day_number=1,
        theme="Temples and Rice Fields",
        morning=ItineraryActivity(
            time_slot="morning",
            place_name="Tanah Lot",
            activity_description="Watch sunrise at the sea temple",
            estimated_duration_hours=2.0,
            estimated_cost="Free",
            travel_tip="Arrive before 7am to avoid crowds",
        ),
    )
    itin = Itinerary(trip=trip, days=[day], overview="A perfect day in Bali.")
    md = itin.to_markdown()
    assert "# Bali — 1-Day Itinerary" in md
    assert "Tanah Lot" in md
    assert "Arrive before 7am" in md


if __name__ == "__main__":
    tests = [
        test_trip_request_valid,
        test_trip_request_date_overrides_days,
        test_trip_request_empty_destination,
        test_trip_request_numeric_destination,
        test_trip_request_invalid_days,
        test_trip_request_end_before_start,
        test_place_result_valid,
        test_place_result_score_clamped,
        test_destination_search_data_to_prompt_context,
        test_itinerary_day_count_mismatch,
        test_itinerary_to_markdown,
    ]
    passed = 0
    for test in tests:
        result = test()
        if result and result.startswith("FAIL"):
            print(f"FAIL  {test.__name__}: {result}")
        else:
            print(f"PASS  {test.__name__}")
            passed += 1
    print(f"\n{passed}/{len(tests)} tests passed")
