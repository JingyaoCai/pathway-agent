"""Critical Care agents."""

from agents.departments.catalog import (
    BedManagerAgent,
    CriticalCareConsultantAgent,
    CriticalCareResourceAgent,
    ICUDoctorAgent,
    ICUResourceAgent,
)

__all__ = [
    "ICUDoctorAgent",
    "ICUResourceAgent",
    "CriticalCareConsultantAgent",
    "CriticalCareResourceAgent",
    "BedManagerAgent",
]
