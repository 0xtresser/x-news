"""Hotness normalization for events.

Hotness is now an absolute event score from the LLM. It does not decay over
time; `effective_hotness` mirrors `base_hotness` so shared thresholds stay
stable regardless of when a historical event was first seen.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from src.db.models import Event

DEACTIVATE_THRESHOLD = 0.5  # events below this effective_hotness are marked inactive


def recalculate_event_hotness(event: Event) -> float:
    """Return the absolute hotness score for an event."""
    return round(max(0, float(event.base_hotness or 0)), 2)


def run_decay_cycle(db: Session) -> int:
    """Sync effective_hotness to base_hotness for all active events.

    Returns the number of events that were deactivated.
    """
    active_events = db.query(Event).filter(Event.is_active == True).all()
    deactivated = 0

    for event in active_events:
        new_hotness = recalculate_event_hotness(event)
        event.effective_hotness = new_hotness

        if new_hotness < DEACTIVATE_THRESHOLD:
            event.is_active = False
            deactivated += 1

    db.commit()
    return deactivated


# Alias used by scanner.py
refresh_all_event_hotness = run_decay_cycle
