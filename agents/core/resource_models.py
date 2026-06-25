"""Resource state placeholders and normalisation helpers.

The final ResourceStateInput format has not been fixed yet. These models keep
the current library runnable with missing resource data while giving future
integrations a stable target shape.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .a2a_protocol import JsonDict, to_jsonable, utc_now_iso


@dataclass(slots=True)
class ResourceAvailability:
    """Availability of a resource type in a hospital department."""

    resource_type: str
    available: bool | None = None
    quantity: float | int | None = None
    unit: str | None = None
    status: str = "unknown"
    notes: str = ""

    def to_dict(self) -> JsonDict:
        """Return a JSON-serialisable representation."""

        return to_jsonable(self)


@dataclass(slots=True)
class ResourceConstraint:
    """Constraint affecting a resource or pathway step."""

    resource_type: str
    severity: str = "unknown"
    description: str = ""
    mitigation_options: list[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        """Return a JSON-serialisable representation."""

        return to_jsonable(self)


@dataclass(slots=True)
class WaitingTime:
    """Waiting time estimate for a resource, diagnostic, or service."""

    resource_type: str
    estimated_wait: str = "unknown"
    unit: str | None = None
    confidence: float = 0.0
    source: str = "not_provided"

    def to_dict(self) -> JsonDict:
        """Return a JSON-serialisable representation."""

        return to_jsonable(self)


@dataclass(slots=True)
class DepartmentResourceState:
    """Normalised resource state for one hospital department."""

    department: str
    availability: list[ResourceAvailability] = field(default_factory=list)
    constraints: list[ResourceConstraint] = field(default_factory=list)
    waiting_times: list[WaitingTime] = field(default_factory=list)
    metadata: JsonDict = field(default_factory=dict)
    raw_state: JsonDict = field(default_factory=dict)

    def to_dict(self) -> JsonDict:
        """Return a JSON-serialisable representation."""

        return to_jsonable(self)


@dataclass(slots=True)
class ResourceStateInput:
    """Top-level placeholder for UK hospital resource state."""

    hospital_site: str = "unknown"
    generated_at: str = field(default_factory=utc_now_iso)
    departments: dict[str, DepartmentResourceState] = field(default_factory=dict)
    raw_data: JsonDict = field(default_factory=dict)

    def get_department(self, department: str) -> DepartmentResourceState | None:
        """Find a department state using normalised department naming."""

        key = normalise_department_key(department)
        if key in self.departments:
            return self.departments[key]
        for existing_key, state in self.departments.items():
            if key in existing_key or existing_key in key:
                return state
        return None

    def to_dict(self) -> JsonDict:
        """Return a JSON-serialisable representation."""

        return to_jsonable(self)


def normalise_department_key(value: str) -> str:
    """Normalise department labels for loose resource-state matching."""

    return (
        value.lower()
        .replace("&", "and")
        .replace("/", " ")
        .replace("-", " ")
        .replace("_", " ")
        .strip()
    )


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


class ResourceStateAdapter:
    """Adapter that accepts future resource formats and exposes a stable model."""

    DEPARTMENT_CONTAINER_KEYS = (
        "departments",
        "department_resources",
        "services",
        "resource_state",
        "resource_context",
    )

    @classmethod
    def normalize(cls, resource_context: Any) -> ResourceStateInput | None:
        """Normalise dict/dataclass resource input into ResourceStateInput."""

        if resource_context is None:
            return None
        if isinstance(resource_context, ResourceStateInput):
            return resource_context
        if hasattr(resource_context, "to_dict"):
            resource_context = resource_context.to_dict()
        if not isinstance(resource_context, dict):
            return ResourceStateInput(raw_data={"unparsed_resource_context": str(resource_context)})

        departments = cls._extract_departments(resource_context)
        return ResourceStateInput(
            hospital_site=str(resource_context.get("hospital_site", resource_context.get("site", "unknown"))),
            generated_at=str(resource_context.get("generated_at", utc_now_iso())),
            departments=departments,
            raw_data=resource_context,
        )

    @classmethod
    def get_department_state(
        cls,
        resource_context: Any,
        department: str,
    ) -> DepartmentResourceState | None:
        """Return normalised resource state for a department if present."""

        normalised = cls.normalize(resource_context)
        if normalised is None:
            return None
        return normalised.get_department(department)

    @classmethod
    def _extract_departments(cls, raw: JsonDict) -> dict[str, DepartmentResourceState]:
        container: Any = None
        for key in cls.DEPARTMENT_CONTAINER_KEYS:
            if key in raw:
                container = raw[key]
                break
        if container is None:
            container = raw

        departments: dict[str, DepartmentResourceState] = {}
        if isinstance(container, dict):
            for department, state in container.items():
                if isinstance(state, dict):
                    parsed = cls._parse_department_state(str(department), state)
                    departments[normalise_department_key(parsed.department)] = parsed
        elif isinstance(container, list):
            for item in container:
                if isinstance(item, dict):
                    department = str(item.get("department", item.get("service", item.get("name", "unknown"))))
                    parsed = cls._parse_department_state(department, item)
                    departments[normalise_department_key(parsed.department)] = parsed
        return departments

    @classmethod
    def _parse_department_state(cls, department: str, raw_state: JsonDict) -> DepartmentResourceState:
        availability: list[ResourceAvailability] = []
        constraints: list[ResourceConstraint] = []
        waiting_times: list[WaitingTime] = []

        for item in _as_list(raw_state.get("availability", raw_state.get("resources"))):
            if isinstance(item, dict):
                availability.append(
                    ResourceAvailability(
                        resource_type=str(item.get("resource_type", item.get("type", item.get("name", "unknown")))),
                        available=item.get("available"),
                        quantity=item.get("quantity", item.get("count")),
                        unit=item.get("unit"),
                        status=str(item.get("status", "unknown")),
                        notes=str(item.get("notes", item.get("description", ""))),
                    )
                )

        for item in _as_list(raw_state.get("constraints", raw_state.get("resource_constraints"))):
            if isinstance(item, dict):
                constraints.append(
                    ResourceConstraint(
                        resource_type=str(item.get("resource_type", item.get("type", "unknown"))),
                        severity=str(item.get("severity", "unknown")),
                        description=str(item.get("description", item.get("constraint", ""))),
                        mitigation_options=[str(option) for option in _as_list(item.get("mitigation_options", item.get("alternatives")))],
                    )
                )

        for item in _as_list(raw_state.get("waiting_times", raw_state.get("waiting_time"))):
            if isinstance(item, dict):
                waiting_times.append(
                    WaitingTime(
                        resource_type=str(item.get("resource_type", item.get("type", "unknown"))),
                        estimated_wait=str(item.get("estimated_wait", item.get("wait", "unknown"))),
                        unit=item.get("unit"),
                        confidence=float(item.get("confidence", 0.5)),
                        source=str(item.get("source", "resource_context")),
                    )
                )

        return DepartmentResourceState(
            department=str(raw_state.get("department", department)),
            availability=availability,
            constraints=constraints,
            waiting_times=waiting_times,
            metadata={key: value for key, value in raw_state.items() if key not in {"availability", "resources", "constraints", "resource_constraints", "waiting_times", "waiting_time"}},
            raw_state=raw_state,
        )
