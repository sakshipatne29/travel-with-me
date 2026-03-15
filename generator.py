from __future__ import annotations

import json
import os
import re

import anthropic
from dotenv import load_dotenv

from models import (
    DestinationSearchData,
    Itinerary,
    ItineraryActivity,
    ItineraryDay,
    TripRequest,
)

load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), ".env"))
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
if not ANTHROPIC_API_KEY:
    raise EnvironmentError("ANTHROPIC_API_KEY not found in .env file.")


# ─────────────────────────────────────────────
# SECTION 1: PLACE NAME CLEANER
# ─────────────────────────────────────────────

def clean_place_name(name: str) -> str:
    """
    Removes common noise patterns from Serper result titles.
    Apply these transformations in order:
      1. Strip trailing year patterns: r'\s*\(\d{4}\)\s*$'
      2. Strip rating patterns: r'\s*\d+\.\d+\.*\s*\(\d[\d,]*\)'
      3. Strip trailing site names after separators: " - ", " | ", " : ", " — "
      4. Strip trailing punctuation: . , : | -
      5. Strip leading/trailing whitespace
    Return the cleaned string. If result is empty, return original.
    """
    if not name:
        return name

    original = name

    # 1. Strip trailing year patterns like (2026)
    name = re.sub(r'\s*\(\d{4}\)\s*$', '', name)

    # 2. Strip rating patterns like 4.6. (6,357) or · 4.4. (9,810)
    name = re.sub(r'\s*·?\s*\d+\.\d+\.?\s*\(\d[\d,]*\)[^·]*', '', name)

    # Also strip middle-dot separated suffix lists like "· 4.6. (6,357)"
    # and "· 1. Shinjuku Gyoen · 4.6..." type patterns
    # Strip everything after " · " followed by a number
    name = re.sub(r'\s*·\s*\d+\..*$', '', name)

    # 3. Strip trailing site names after separators
    for sep in [" — ", " - ", " | ", " : ", ": "]:
        if sep in name:
            name = name.split(sep)[0].strip()

    # 4. Strip trailing punctuation
    name = name.rstrip('.,:|·-').strip()

    # 5. Strip leading/trailing whitespace
    name = name.strip()

    # If result is empty, return original
    if not name:
        return original

    return name


# ─────────────────────────────────────────────
# SECTION 2: PROMPT BUILDER
# ─────────────────────────────────────────────

def build_system_prompt() -> str:
    """Returns the system prompt string for Claude."""
    return """You are an expert travel planner with deep knowledge of destinations worldwide. Your job is to create detailed, personalised, day-by-day travel itineraries.

You always respond with a valid JSON object and nothing else. No markdown fences, no preamble, no explanation — pure JSON only.

The JSON must follow this exact schema:
{
  "overview": "<2-3 sentence trip summary>",
  "days": [
    {
      "day_number": 1,
      "date_label": "<e.g. Day 1 or Monday April 7>",
      "theme": "<short evocative theme for the day>",
      "morning": {
        "time_slot": "morning",
        "place_name": "<name>",
        "activity_description": "<2-3 sentences>",
        "estimated_duration_hours": 2.0,
        "estimated_cost": "<e.g. Free, $10-$20, ¥1000>",
        "travel_tip": "<one practical tip>"
      },
      "afternoon": { },
      "evening": { },
      "daily_tip": "<one overall tip for the day>"
    }
  ]
}

Rules you must follow:
- Generate exactly the requested number of day objects in the days array
- Every day must have morning, afternoon, and evening filled
- Use real place names from the provided search data wherever possible
- Distribute places logically — group nearby attractions on the same day to minimise travel time
- Match activity intensity to travel_style:
    relaxed → 2 activities max per day, longer durations
    balanced → 3 activities per day, mix of pace
    packed → 3 full activities per day, shorter durations, squeeze in extras in travel_tip
- Match cost estimates to budget_level:
    budget    → prioritise free and low-cost options, flag paid entry fees explicitly
    mid-range → mix of free and paid, moderate restaurants
    luxury    → premium experiences, fine dining, private tours where relevant
- If start_date is provided, set date_label to the actual date (e.g. "Monday, June 1"). Otherwise use "Day 1", "Day 2" etc.
- Keep activity_description practical and vivid — what to do, what to see, what to eat
- travel_tip must be genuinely useful — transport, timing, booking, etiquette, or money-saving advice
- Never repeat the same place across different days
- Respond with JSON only. No other text whatsoever."""


def build_user_prompt(
    trip: TripRequest,
    search_data: DestinationSearchData,
) -> str:
    """Builds the user-turn prompt combining trip details and search context."""
    lines = [
        f"Plan a {trip.num_days}-day {trip.travel_style} itinerary for "
        f"{trip.destination} with a {trip.budget_level} budget.",
    ]

    if trip.start_date is not None and trip.end_date is not None:
        lines.append(f"Travel dates: {trip.start_date} to {trip.end_date}.")

    lines.append("")
    lines.append("Use the following research data to inform your plan:")
    lines.append(search_data.to_prompt_context())
    lines.append("")
    lines.append(
        "IMPORTANT: Clean up any noisy place names from the research data. "
        'Use proper place names only (e.g. "Senso-ji Temple" '
        'not "Top Attractions in Tokyo · 1. Senso-ji Temple · 4.4").'
    )
    lines.append(f"Generate exactly {trip.num_days} days. Return JSON only.")

    return "\n".join(lines)


# ─────────────────────────────────────────────
# SECTION 3: CLAUDE API CALL
# ─────────────────────────────────────────────

def call_claude(
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 4096,
) -> str:
    """Calls the Anthropic Claude API and returns the raw text response."""
    try:
        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        message = client.messages.create(
            model="claude-sonnet-4-5",
            max_tokens=max_tokens,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        return message.content[0].text
    except anthropic.APIConnectionError:
        raise RuntimeError("Could not connect to Claude API.")
    except anthropic.RateLimitError:
        raise RuntimeError("Claude API rate limit reached.")
    except anthropic.APIStatusError as e:
        raise RuntimeError(f"Claude API error: {e.status_code}")


# ─────────────────────────────────────────────
# SECTION 4: RESPONSE PARSER
# ─────────────────────────────────────────────

def _build_activity(slot_dict: dict | None, time_slot: str) -> ItineraryActivity | None:
    """Helper to build an ItineraryActivity from a dict, cleaning the place name."""
    if not slot_dict:
        return None
    try:
        raw_name = slot_dict.get("place_name", "")
        clean_name = clean_place_name(raw_name) if raw_name else raw_name
        return ItineraryActivity(
            time_slot=time_slot,
            place_name=clean_name,
            activity_description=slot_dict.get("activity_description", ""),
            estimated_duration_hours=float(slot_dict.get("estimated_duration_hours", 2.0)),
            estimated_cost=slot_dict.get("estimated_cost", ""),
            travel_tip=slot_dict.get("travel_tip", ""),
        )
    except Exception:
        return None


def parse_claude_response(
    raw_text: str,
    trip: TripRequest,
) -> Itinerary:
    """Parses Claude's raw JSON string response into an Itinerary."""
    try:
        # Step 1 — Extract JSON from the response
        parsed = None
        try:
            parsed = json.loads(raw_text)
        except json.JSONDecodeError:
            match = re.search(r'\{.*\}', raw_text, re.DOTALL)
            if match:
                try:
                    parsed = json.loads(match.group())
                except json.JSONDecodeError:
                    pass

        if parsed is None:
            raise ValueError(
                f"Claude returned invalid JSON. Raw response: {raw_text[:200]}"
            )

        # Step 2 — Validate top-level keys
        if "overview" not in parsed or "days" not in parsed:
            raise ValueError("Missing required keys in response.")

        # Step 3 — Build ItineraryDay objects
        days = []
        for idx, day_dict in enumerate(parsed["days"]):
            day_number = day_dict.get("day_number", idx + 1)
            morning = _build_activity(day_dict.get("morning"), "morning")
            afternoon = _build_activity(day_dict.get("afternoon"), "afternoon")
            evening = _build_activity(day_dict.get("evening"), "evening")

            day = ItineraryDay(
                day_number=day_number,
                date_label=day_dict.get("date_label", ""),
                theme=day_dict.get("theme", ""),
                morning=morning,
                afternoon=afternoon,
                evening=evening,
                daily_tip=day_dict.get("daily_tip", ""),
            )
            days.append(day)

        # Step 4 — Handle day count mismatch gracefully
        if len(days) != trip.num_days:
            if len(days) < trip.num_days:
                # Pad with empty days
                while len(days) < trip.num_days:
                    days.append(ItineraryDay(
                        day_number=len(days) + 1,
                        theme="Free exploration day",
                    ))
            else:
                # Truncate
                days = days[:trip.num_days]

        # Step 5 — Construct and return Itinerary
        return Itinerary(
            trip=trip,
            days=days,
            overview=parsed.get("overview", ""),
        )

    except (ValueError, KeyError):
        raise
    except Exception as e:
        raise ValueError(
            f"Failed to parse Claude response: {e}. "
            f"Raw response (first 300 chars): {raw_text[:300]}"
        )


# ─────────────────────────────────────────────
# SECTION 5: MAIN PIPELINE FUNCTION
# ─────────────────────────────────────────────

def generate_itinerary(
    trip: TripRequest,
    search_data: DestinationSearchData,
    on_progress: callable = None,
) -> Itinerary:
    """
    End-to-end function: takes a TripRequest + DestinationSearchData,
    returns a complete Itinerary.
    """
    if on_progress:
        on_progress("Building your itinerary prompt...")

    system_prompt = build_system_prompt()
    user_prompt = build_user_prompt(trip, search_data)

    if on_progress:
        on_progress("Calling Claude to generate itinerary...")

    try:
        raw = call_claude(system_prompt, user_prompt)
    except RuntimeError:
        raise

    if on_progress:
        on_progress("Parsing and structuring itinerary...")

    try:
        itinerary = parse_claude_response(raw, trip)
    except ValueError:
        raise

    if on_progress:
        on_progress("Itinerary ready!")

    return itinerary
