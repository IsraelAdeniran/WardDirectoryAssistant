# freshness.py
# Decides whether a directory record is fresh or stale, and gives the reason.
# Organisation records go stale after a set number of days, while assignment records also go stale when last checked before a staff rotation date.
# The limits and rotation dates come from config.py so a directory owner could change them without editing this file.
# Freshness is decided by code rather than by Gemma, so the same record always gets the same result.

from dataclasses import dataclass, field
from datetime import date

import config

# The three possible freshness results
FRESH = "fresh"
STALE = "stale"
UNKNOWN = "unknown"


def format_date(value):
    # Formats a date as "12 Oct 2026" for messages shown to the administrator
    return f"{value.day} {value:%b %Y}"


@dataclass
class FreshnessResult:
    # The outcome of checking one record
    # A record can break more than one rule, so every reason is kept
    status: str
    age_days: int | None
    reasons: list = field(default_factory=list)

    @property
    def needs_verification(self):
        # Stale and undated records both need checking before use
        # A record with no date cannot be shown as verified
        return self.status != FRESH

    def summary(self):
        # One line describing the result, used in the display and in saved results
        if self.status == FRESH:
            return f"Fresh: last verified {self.age_days} days ago"
        return f"{self.status.capitalize()}: " + "; ".join(self.reasons)


class FreshnessChecker:
    # Applies the freshness rules to directory records
    # Today's date and the rotation dates can be passed in so tests can try different situations without editing config.py

    def __init__(self, today=None, rotation_dates=None,
                 organisation_max_age=config.ORGANISATION_MAX_AGE_DAYS,
                 assignment_max_age=config.ASSIGNMENT_MAX_AGE_DAYS):
        # Uses the fixed test date unless another date is given
        self.today = today or date.fromisoformat(config.TEST_TODAY)

        # An empty list is allowed, so None is checked explicitly rather than using "or"
        if rotation_dates is None:
            rotation_dates = config.ROTATION_DATES
        self.rotation_dates = sorted(date.fromisoformat(d) for d in rotation_dates)

        self.organisation_max_age = organisation_max_age
        self.assignment_max_age = assignment_max_age

    def latest_rotation(self):
        # Returns the most recent rotation on or before today, or None if there has not been one
        past_rotations = [d for d in self.rotation_dates if d <= self.today]
        return past_rotations[-1] if past_rotations else None

    def check(self, record):
        # Works out whether one record is fresh, stale or undated
        # The record needs a record_type ("organisation" or "assignment") and a last_verified date or None
        if record.last_verified is None:
            return FreshnessResult(UNKNOWN, None, ["No last-verified date is recorded"])

        age_days = (self.today - record.last_verified).days
        reasons = []

        # Rule 1: every record has a maximum age, shorter for assignments because staff move more often
        max_age = self.assignment_max_age if record.record_type == "assignment" else self.organisation_max_age
        if age_days > max_age:
            reasons.append(f"Last verified {age_days} days ago (limit {max_age})")

        # Rule 2: an assignment checked before the latest rotation may describe a registrar who has since moved
        if record.record_type == "assignment":
            rotation = self.latest_rotation()
            if rotation is not None and record.last_verified < rotation:
                reasons.append(f"Last verified before the {format_date(rotation)} rotation")

        status = STALE if reasons else FRESH
        return FreshnessResult(status, age_days, reasons)
