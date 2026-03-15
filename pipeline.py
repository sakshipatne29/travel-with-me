from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass, field
from datetime import date, datetime

from models import (
    DestinationSearchData,
    Itinerary,
    TripRequest,
)
from search import gather_search_data
from generator import generate_itinerary


# ─────────────────────────────────────────────
# SECTION 1: PIPELINE RESULT MODEL
# ─────────────────────────────────────────────

@dataclass
class PipelineResult:
    success: bool
    trip: TripRequest | None = None
    search_data: DestinationSearchData | None = None
    itinerary: Itinerary | None = None
    error_message: str = ""
    search_duration_seconds: float = 0.0
    generation_duration_seconds: float = 0.0
    total_duration_seconds: float = 0.0

    @property
    def total_places_found(self) -> int:
        if self.search_data is None:
            return 0
        return self.search_data.total_places

    @property
    def summary(self) -> str:
        if self.success:
            return (
                f"\u2713 {self.trip.destination} | "
                f"{self.trip.num_days} days | "
                f"{self.total_places_found} places found | "
                f"generated in {self.total_duration_seconds:.1f}s"
            )
        return f"\u2717 Failed: {self.error_message}"


# ─────────────────────────────────────────────
# SECTION 2: CORE PIPELINE FUNCTION
# ─────────────────────────────────────────────

def run_pipeline(
    destination: str,
    num_days: int,
    start_date: date | None = None,
    end_date: date | None = None,
    travel_style: str = "balanced",
    budget_level: str = "mid-range",
    on_progress: callable = None,
) -> PipelineResult:
    """
    Runs the full search -> generate pipeline.
    Returns a PipelineResult in all cases — never raises.
    """
    # Step 1: Validate inputs and build TripRequest
    try:
        trip = TripRequest(
            destination=destination,
            num_days=num_days,
            start_date=start_date,
            end_date=end_date,
            travel_style=travel_style,
            budget_level=budget_level,
        )
    except (ValueError, Exception) as e:
        return PipelineResult(
            success=False,
            error_message=f"Invalid trip details: {e}",
        )

    # Step 2: Run search phase
    try:
        search_start = time.time()
        search_data = gather_search_data(trip, on_progress=on_progress)
        search_duration_seconds = time.time() - search_start
    except RuntimeError as e:
        if "Rate limit exceeded" in str(e):
            return PipelineResult(
                success=False,
                trip=trip,
                error_message="Serper API rate limit reached. Please wait and try again.",
            )
        return PipelineResult(
            success=False,
            trip=trip,
            error_message=f"Search failed: {e}",
        )
    except Exception as e:
        return PipelineResult(
            success=False,
            trip=trip,
            error_message=f"Search failed: {e}",
        )

    # Step 3: Run generation phase
    try:
        gen_start = time.time()
        itinerary = generate_itinerary(trip, search_data, on_progress=on_progress)
        generation_duration_seconds = time.time() - gen_start
    except RuntimeError as e:
        return PipelineResult(
            success=False,
            trip=trip,
            search_data=search_data,
            error_message=f"Generation failed: {e}",
            search_duration_seconds=search_duration_seconds,
        )
    except ValueError as e:
        return PipelineResult(
            success=False,
            trip=trip,
            search_data=search_data,
            error_message=f"Could not parse itinerary: {e}",
            search_duration_seconds=search_duration_seconds,
        )

    # Step 4: Calculate total duration
    total = search_duration_seconds + generation_duration_seconds

    # Step 5: Return success result
    return PipelineResult(
        success=True,
        trip=trip,
        search_data=search_data,
        itinerary=itinerary,
        search_duration_seconds=search_duration_seconds,
        generation_duration_seconds=generation_duration_seconds,
        total_duration_seconds=total,
    )


# ─────────────────────────────────────────────
# SECTION 3: OUTPUT SAVER
# ─────────────────────────────────────────────

def save_itinerary(
    result: PipelineResult,
    output_dir: str = ".",
) -> tuple[str, str]:
    """
    Saves the itinerary from a successful PipelineResult
    to markdown and JSON files.
    """
    if not os.path.isdir(output_dir):
        raise IOError(f"Output directory does not exist: {output_dir}")

    destination_slug = (
        result.trip.destination
        .lower()
        .replace(", ", "_")
        .replace(" ", "_")
    )
    base = f"{destination_slug}_{result.trip.num_days}days"
    md_path = os.path.join(output_dir, f"{base}.md")
    json_path = os.path.join(output_dir, f"{base}.json")

    # Write markdown
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(result.itinerary.to_markdown())

    # Build JSON data
    json_data = {
        "trip": result.trip.model_dump(mode="json"),
        "overview": result.itinerary.overview,
        "generated_at": result.itinerary.generated_at.isoformat(),
        "search_duration_seconds": result.search_duration_seconds,
        "generation_duration_seconds": result.generation_duration_seconds,
        "total_duration_seconds": result.total_duration_seconds,
        "places_found": result.total_places_found,
        "days": [
            {
                "day_number": day.day_number,
                "date_label": day.date_label,
                "theme": day.theme,
                "daily_tip": day.daily_tip,
                "activities": [
                    {
                        "time_slot": a.time_slot,
                        "place_name": a.place_name,
                        "activity_description": a.activity_description,
                        "estimated_duration_hours": a.estimated_duration_hours,
                        "estimated_cost": a.estimated_cost,
                        "travel_tip": a.travel_tip,
                    }
                    for a in day.activities
                ],
            }
            for day in result.itinerary.days
        ],
    }

    # Write JSON
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(json_data, f, indent=2, ensure_ascii=False)

    return md_path, json_path


# ─────────────────────────────────────────────
# SECTION 4: CLI INTERFACE
# ─────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Generate a travel itinerary"
    )
    parser.add_argument(
        "destination",
        type=str,
        help='Destination e.g. "Tokyo, Japan"',
    )
    parser.add_argument(
        "days",
        type=int,
        help="Number of days (1-30)",
    )
    parser.add_argument(
        "--style",
        type=str,
        default="balanced",
        choices=["balanced", "relaxed", "packed"],
        help="Travel style (default: balanced)",
    )
    parser.add_argument(
        "--budget",
        type=str,
        default="mid-range",
        choices=["budget", "mid-range", "luxury"],
        help="Budget level (default: mid-range)",
    )
    parser.add_argument(
        "--start",
        type=str,
        default=None,
        help="Start date in YYYY-MM-DD format (optional)",
    )
    parser.add_argument(
        "--end",
        type=str,
        default=None,
        help="End date in YYYY-MM-DD format (optional)",
    )
    parser.add_argument(
        "--save",
        action="store_true",
        help="Save itinerary to .md and .json files",
    )

    args = parser.parse_args()

    # Parse dates
    start_date = date.fromisoformat(args.start) if args.start else None
    end_date = date.fromisoformat(args.end) if args.end else None

    # Print header
    print(f"\n{'='*60}")
    print(f"  TravelWithMe — AI Itinerary Planner")
    print(f"{'='*60}")
    print(f"  Destination : {args.destination}")
    print(f"  Days        : {args.days}")
    print(f"  Style       : {args.style}")
    print(f"  Budget      : {args.budget}")
    if start_date:
        print(f"  Dates       : {start_date} \u2192 {end_date}")
    print(f"{'='*60}\n")

    # Run pipeline
    result = run_pipeline(
        destination=args.destination,
        num_days=args.days,
        start_date=start_date,
        end_date=end_date,
        travel_style=args.style,
        budget_level=args.budget,
        on_progress=print,
    )

    # Print result
    print(f"\n{result.summary}")

    if not result.success:
        print(f"Error: {result.error_message}")
        sys.exit(1)

    # Timing breakdown
    print(f"\nTiming:")
    print(f"  Search     : {result.search_duration_seconds:.1f}s")
    print(f"  Generation : {result.generation_duration_seconds:.1f}s")
    print(f"  Total      : {result.total_duration_seconds:.1f}s")

    # Places summary
    print(f"\nPlaces found:")
    print(f"  Attractions : {len(result.search_data.top_attractions)}")
    print(f"  Restaurants : {len(result.search_data.restaurants)}")
    print(f"  Hidden gems : {len(result.search_data.hidden_gems)}")

    # Full markdown itinerary
    print(f"\n{'='*60}")
    print(result.itinerary.to_markdown())
    print(f"{'='*60}\n")

    # Save if requested
    if args.save:
        md_path, json_path = save_itinerary(result)
        print(f"Saved:")
        print(f"  Markdown : {md_path}")
        print(f"  JSON     : {json_path}")
