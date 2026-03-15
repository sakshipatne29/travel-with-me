from __future__ import annotations

from datetime import date, datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, model_validator


class TripRequest(BaseModel):
    destination: str
    num_days: int
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    travel_style: Literal["balanced", "relaxed", "packed"] = "balanced"
    budget_level: Literal["budget", "mid-range", "luxury"] = "mid-range"

    @model_validator(mode="after")
    def validate_trip(self) -> "TripRequest":
        self.destination = self.destination.strip()
        if not self.destination:
            raise ValueError("destination cannot be empty")
        if self.destination.isnumeric():
            raise ValueError("destination cannot be purely numeric")
        if self.num_days < 1 or self.num_days > 30:
            raise ValueError("num_days must be between 1 and 30")
        if self.start_date is not None and self.end_date is not None:
            if self.end_date <= self.start_date:
                raise ValueError("end_date must be after start_date")
            span = (self.end_date - self.start_date).days + 1
            if span > 30:
                raise ValueError("date range cannot exceed 30 days")
            self.num_days = span
        return self

    @property
    def month_name(self) -> Optional[str]:
        """Returns month name of start_date (e.g. 'April') or None."""
        if self.start_date is None:
            return None
        return self.start_date.strftime("%B")


class PlaceResult(BaseModel):
    name: str
    description: str
    category: Literal["attraction", "restaurant", "hidden_gem"]
    snippet: str
    source_url: Optional[str] = None
    relevance_score: float = 3.0

    @model_validator(mode="after")
    def validate_place(self) -> "PlaceResult":
        self.name = self.name.strip()
        self.description = self.description.strip()
        if not self.name:
            raise ValueError("name cannot be empty")
        if self.relevance_score < 1.0:
            self.relevance_score = 1.0
        elif self.relevance_score > 5.0:
            self.relevance_score = 5.0
        return self


class SeasonalContext(BaseModel):
    weather_summary: str = "Weather information not available."
    best_time_notes: str = ""
    events: List[str] = []
    travel_advisories: List[str] = []

    @property
    def has_useful_info(self) -> bool:
        """Returns True if any field has non-default content."""
        return (
            self.weather_summary != "Weather information not available."
            or bool(self.best_time_notes)
            or bool(self.events)
            or bool(self.travel_advisories)
        )


class DestinationSearchData(BaseModel):
    destination: str
    num_days: int
    travel_style: str
    budget_level: str
    top_attractions: List[PlaceResult] = []
    restaurants: List[PlaceResult] = []
    hidden_gems: List[PlaceResult] = []
    practical_tips: List[str] = []
    seasonal_context: Optional[SeasonalContext] = None
    search_timestamp: datetime = Field(default_factory=datetime.now)
    raw_query_log: List[str] = []

    @property
    def total_places(self) -> int:
        """Returns total count across all three place lists."""
        return len(self.top_attractions) + len(self.restaurants) + len(self.hidden_gems)

    def to_prompt_context(self) -> str:
        """
        Returns a clean formatted string summarising all search data,
        suitable for injecting directly into an LLM prompt.
        """
        lines = [
            f"DESTINATION: {self.destination}",
            f"DURATION: {self.num_days} days",
            f"TRAVEL STYLE: {self.travel_style}",
            f"BUDGET: {self.budget_level}",
        ]

        if self.top_attractions:
            lines.append("TOP ATTRACTIONS:")
            for p in self.top_attractions:
                lines.append(f"- {p.name}: {p.description}")
        else:
            lines.append("TOP ATTRACTIONS: None found.")

        if self.restaurants:
            lines.append("RESTAURANTS & FOOD:")
            for p in self.restaurants:
                lines.append(f"- {p.name}: {p.description}")
        else:
            lines.append("RESTAURANTS & FOOD: None found.")

        if self.hidden_gems:
            lines.append("HIDDEN GEMS:")
            for p in self.hidden_gems:
                lines.append(f"- {p.name}: {p.description}")
        else:
            lines.append("HIDDEN GEMS: None found.")

        if self.practical_tips:
            lines.append("PRACTICAL TIPS:")
            for tip in self.practical_tips:
                lines.append(f"- {tip}")
        else:
            lines.append("PRACTICAL TIPS: None found.")

        if self.seasonal_context is None:
            lines.append("SEASONAL CONTEXT: Not available.")
        else:
            sc = self.seasonal_context
            events_str = ", ".join(sc.events) if sc.events else "None"
            advisories_str = ", ".join(sc.travel_advisories) if sc.travel_advisories else "None"
            lines.append("SEASONAL CONTEXT:")
            lines.append(f"Weather: {sc.weather_summary}")
            lines.append(f"Notes: {sc.best_time_notes}")
            lines.append(f"Events: {events_str}")
            lines.append(f"Advisories: {advisories_str}")

        return "\n".join(lines)


class ItineraryActivity(BaseModel):
    time_slot: Literal["morning", "afternoon", "evening"]
    place_name: str
    activity_description: str
    estimated_duration_hours: float = 2.0
    estimated_cost: str = ""
    travel_tip: str = ""


class ItineraryDay(BaseModel):
    day_number: int
    date_label: str = ""
    theme: str = ""
    morning: Optional[ItineraryActivity] = None
    afternoon: Optional[ItineraryActivity] = None
    evening: Optional[ItineraryActivity] = None
    daily_tip: str = ""

    @property
    def activities(self) -> List[ItineraryActivity]:
        """Returns list of non-None activities in time order."""
        result = []
        for activity in (self.morning, self.afternoon, self.evening):
            if activity is not None:
                result.append(activity)
        return result


class Itinerary(BaseModel):
    trip: TripRequest
    days: List[ItineraryDay]
    overview: str = ""
    generated_at: datetime = Field(default_factory=datetime.now)

    @model_validator(mode="after")
    def validate_day_count(self) -> "Itinerary":
        if len(self.days) != self.trip.num_days:
            raise ValueError(
                f"days count ({len(self.days)}) must match trip.num_days ({self.trip.num_days})"
            )
        return self

    def to_markdown(self) -> str:
        """Returns the full itinerary as a clean markdown string."""
        lines = [
            f"# {self.trip.destination} — {self.trip.num_days}-Day Itinerary",
        ]
        if self.overview:
            lines.append(self.overview)
        lines.append("---")

        for day in self.days:
            theme_part = f" — {day.theme}" if day.theme else ""
            lines.append(f"## Day {day.day_number}{theme_part}")
            if day.date_label:
                lines.append(f"**Date:** {day.date_label}")

            for slot_name, activity in [
                ("Morning", day.morning),
                ("Afternoon", day.afternoon),
                ("Evening", day.evening),
            ]:
                if activity is None:
                    continue
                lines.append(f"**{slot_name}**")
                lines.append(f"{activity.place_name} — {activity.activity_description}")
                duration_line = f"Duration: {activity.estimated_duration_hours}h"
                if activity.estimated_cost:
                    duration_line += f" | Cost: {activity.estimated_cost}"
                lines.append(duration_line)
                if activity.travel_tip:
                    lines.append(f"Tip: {activity.travel_tip}")

            if day.daily_tip:
                lines.append(f"**Daily tip:** {day.daily_tip}")

            lines.append("---")

        return "\n".join(lines)
