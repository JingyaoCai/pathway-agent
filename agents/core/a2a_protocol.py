"""Lightweight A2A-style protocol objects used by the MDT agent library.

The objects in this module intentionally depend only on the Python standard
library. They are JSON serialisable by design and provide the internal contract
between the orchestrator, clinical agents, resource agents, and later MDT
discussion steps.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4


JsonDict = dict[str, Any]


def utc_now_iso() -> str:
    """Return a timezone-aware UTC timestamp in ISO-8601 form."""

    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    """Create a stable-looking identifier for tasks, messages, and artifacts."""

    return f"{prefix}_{uuid4().hex}"


def to_jsonable(value: Any) -> Any:
    """Convert dataclasses and nested values into JSON-serialisable objects."""

    if is_dataclass(value):
        return to_jsonable(asdict(value))
    if isinstance(value, dict):
        return {str(key): to_jsonable(child) for key, child in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(child) for child in value]
    if isinstance(value, datetime):
        return value.isoformat()
    return value


@dataclass(slots=True)
class AgentCard:
    """Public capability description for an agent."""

    agent_id: str
    name: str
    role: str
    department: str
    description: str
    capabilities: list[str]
    input_schema: JsonDict
    output_schema: JsonDict
    supported_message_types: list[str]
    safety_constraints: list[str]
    resource_dependencies: list[str]
    escalation_triggers: list[str]
    version: str = "0.1.0"

    def to_dict(self) -> JsonDict:
        """Return a JSON-serialisable representation."""

        return to_jsonable(self)


@dataclass(slots=True)
class A2AMessage:
    """A structured message exchanged between two agents."""

    sender_agent_id: str
    receiver_agent_id: str
    task_id: str
    message_type: str
    payload: JsonDict
    metadata: JsonDict = field(default_factory=dict)
    message_id: str = field(default_factory=lambda: new_id("msg"))
    timestamp: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        """Return a JSON-serialisable representation."""

        return to_jsonable(self)


@dataclass(slots=True)
class A2ATask:
    """A unit of work requested through the A2A-style protocol."""

    task_type: str
    patient_context: JsonDict
    resource_context: JsonDict | None = None
    requested_capabilities: list[str] = field(default_factory=list)
    priority: str = "routine"
    status: str = "created"
    task_id: str = field(default_factory=lambda: new_id("task"))
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    metadata: JsonDict = field(default_factory=dict)

    def mark_in_progress(self) -> None:
        """Move the task into an in-progress state."""

        self.status = "in_progress"
        self.updated_at = utc_now_iso()

    def mark_completed(self) -> None:
        """Move the task into a completed state."""

        self.status = "completed"
        self.updated_at = utc_now_iso()

    def to_dict(self) -> JsonDict:
        """Return a JSON-serialisable representation."""

        return to_jsonable(self)


@dataclass(slots=True)
class A2AArtifact:
    """Structured output produced by an agent for a task."""

    task_id: str
    produced_by: str
    artifact_type: str
    content: JsonDict
    confidence: float
    assumptions: list[str]
    risks: list[str]
    resource_implications: list[str]
    required_follow_up: list[str]
    artifact_id: str = field(default_factory=lambda: new_id("artifact"))

    def to_dict(self) -> JsonDict:
        """Return a JSON-serialisable representation."""

        return to_jsonable(self)


@dataclass(slots=True)
class ClinicalOpinion:
    """Standard response contract for clinical and resource agents."""

    agent_id: str
    department: str
    clinical_summary: str
    recommendations: list[str]
    contraindications_or_warnings: list[str]
    required_diagnostics: list[str]
    required_treatments: list[str]
    required_monitoring: list[str]
    resource_requests: list[str]
    estimated_timeline: list[str]
    escalation_criteria: list[str]
    discharge_considerations: list[str]
    confidence: float
    assumptions: list[str]
    safety_flags: list[str]
    validation_status: str = "draft_requires_clinician_validation"
    resource_implications: list[str] = field(default_factory=list)
    dependencies_on_other_departments: list[str] = field(default_factory=list)
    metadata: JsonDict = field(default_factory=dict)

    def to_dict(self) -> JsonDict:
        """Return a JSON-serialisable representation."""

        return to_jsonable(self)


AgentResponse = ClinicalOpinion


@dataclass(slots=True)
class Step2AgentCallResult:
    """Result produced by Step_2_Call_Relevant_Agents."""

    selected_agents: list[JsonDict]
    skipped_agents_with_reason: list[JsonDict]
    task_id: str
    messages: list[JsonDict]
    artifacts: list[JsonDict]
    clinical_opinions: list[JsonDict]
    resource_opinions: list[JsonDict]
    safety_flags: list[str]
    unresolved_conflicts: list[str]
    assumptions: list[str]
    next_step_payload_for_mdt_discussion_loop: JsonDict

    def to_dict(self) -> JsonDict:
        """Return a JSON-serialisable representation."""

        return to_jsonable(self)
