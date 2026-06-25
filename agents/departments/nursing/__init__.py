"""Nursing agents."""

from agents.departments.catalog import (
    CriticalCareNurseAgent,
    CriticalCareNursingResourceAgent,
    SpecialistNurseAgent,
    SpecialistNursingResourceAgent,
    WardNursingAgent,
    WardNursingResourceAgent,
)

__all__ = [
    "WardNursingAgent",
    "WardNursingResourceAgent",
    "SpecialistNurseAgent",
    "SpecialistNursingResourceAgent",
    "CriticalCareNurseAgent",
    "CriticalCareNursingResourceAgent",
]
