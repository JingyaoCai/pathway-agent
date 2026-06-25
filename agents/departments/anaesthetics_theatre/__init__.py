"""Anaesthetics, theatre, and perioperative agents."""

from agents.departments.catalog import (
    AnaesthetistAgent,
    AnaestheticsResourceAgent,
    PerioperativeCareAgent,
    TheatreCoordinatorAgent,
    TheatreResourceAgent,
)

__all__ = [
    "AnaesthetistAgent",
    "AnaestheticsResourceAgent",
    "TheatreCoordinatorAgent",
    "TheatreResourceAgent",
    "PerioperativeCareAgent",
]
