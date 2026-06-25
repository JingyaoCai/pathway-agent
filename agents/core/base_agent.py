"""Base classes for A2A-compatible MDT agents."""

from __future__ import annotations

import re
from abc import ABC
from typing import Any, Callable

from .a2a_protocol import (
    A2AArtifact,
    A2ATask,
    AgentCard,
    ClinicalOpinion,
    JsonDict,
)
from .resource_models import DepartmentResourceState, ResourceStateAdapter


Reasoner = Callable[[JsonDict, JsonDict | None, "BaseAgent", JsonDict], ClinicalOpinion | JsonDict]


CLINICAL_OPINION_SCHEMA: JsonDict = {
    "type": "object",
    "required": [
        "agent_id",
        "department",
        "clinical_summary",
        "recommendations",
        "contraindications_or_warnings",
        "required_diagnostics",
        "required_treatments",
        "required_monitoring",
        "resource_requests",
        "estimated_timeline",
        "escalation_criteria",
        "discharge_considerations",
        "confidence",
        "assumptions",
        "safety_flags",
        "validation_status",
    ],
}


TASK_INPUT_SCHEMA: JsonDict = {
    "type": "object",
    "properties": {
        "patient_context": {"type": "object"},
        "resource_context": {"type": ["object", "null"]},
        "requested_capabilities": {"type": "array", "items": {"type": "string"}},
    },
}


def context_to_text(value: Any) -> str:
    """Flatten nested context into lower-case searchable text."""

    if value is None:
        return ""
    if isinstance(value, dict):
        return " ".join(context_to_text(child) for child in value.values())
    if isinstance(value, list):
        return " ".join(context_to_text(child) for child in value)
    return str(value).lower()


def extract_patient_summary(patient_context: JsonDict) -> str:
    """Return a minimal patient summary without relying on direct identifiers."""

    clinical = patient_context.get("clinical_information_input", patient_context)
    patient_info = clinical.get("patient_information", {}) if isinstance(clinical, dict) else {}
    age = patient_info.get("age", "age not stated") if isinstance(patient_info, dict) else "age not stated"
    sex = patient_info.get("sex", "sex not stated") if isinstance(patient_info, dict) else "sex not stated"
    chief_complaint = clinical.get("chief_complaint", "chief complaint not stated") if isinstance(clinical, dict) else "chief complaint not stated"
    diagnosis = clinical.get("preliminary_diagnosis", patient_context.get("preliminary_diagnosis", [])) if isinstance(clinical, dict) else []
    if isinstance(diagnosis, list):
        diagnosis_text = "; ".join(str(item) for item in diagnosis[:3])
    else:
        diagnosis_text = str(diagnosis)
    return f"{age}, {sex}; presenting problem: {chief_complaint}; preliminary diagnosis: {diagnosis_text or 'not stated'}."


def text_has_any(text: str, keywords: list[str]) -> bool:
    """Return true when any keyword or phrase is present in text."""

    return any(keyword.lower() in text for keyword in keywords)


def detect_high_severity(patient_context: JsonDict, identified_services: list[str] | None = None) -> bool:
    """Detect high acuity signals from the patient context and selected services."""

    text = context_to_text(patient_context)
    services = " ".join(identified_services or []).lower()
    high_severity_terms = [
        "sepsis",
        "septic",
        "shock",
        "hypotension",
        "icu",
        "hdu",
        "critical care",
        "gcs 14",
        "gcs 13",
        "gcs 12",
        "gcs 11",
        "gcs 10",
        "gcs 9",
        "gcs 8",
        "lactate",
        "respiratory failure",
        "organ failure",
        "perforation",
        "peritonitis",
        "stroke thrombolysis",
        "major haemorrhage",
        "dka",
    ]
    return text_has_any(text, high_severity_terms) or text_has_any(services, ["icu", "hdu", "critical care", "resus"])


def detect_theatre_need(patient_context: JsonDict, identified_services: list[str] | None = None) -> bool:
    """Detect whether the pathway likely needs theatre or perioperative support."""

    text = context_to_text(patient_context)
    services = " ".join(identified_services or []).lower()
    theatre_terms = [
        "operation",
        "operative",
        "theatre",
        "surgery",
        "appendicectomy",
        "laparoscopic",
        "anaesthetic",
        "fracture fixation",
        "incision and drainage",
    ]
    return text_has_any(text, theatre_terms) or text_has_any(services, ["surgery", "theatre", "anaesthetic", "orthopaedic", "urology", "vascular"])


class BaseAgent(ABC):
    """Base class for agents that expose AgentCard and handle A2A tasks."""

    agent_id = "base_agent"
    name = "Base Agent"
    department = "Core"
    role = "base"
    description = "Base class for MDT pathway agents."
    capabilities: list[str] = []
    supported_message_types = ["task.request", "opinion.request", "resource.query", "artifact.review"]
    safety_constraints = [
        "All outputs are draft clinical decision support and require clinician validation.",
        "The agent must not produce a final inpatient pathway in isolation.",
    ]
    resource_dependencies: list[str] = []
    escalation_triggers: list[str] = []
    input_schema = TASK_INPUT_SCHEMA
    output_schema = CLINICAL_OPINION_SCHEMA
    artifact_type = "clinical_opinion"
    service_aliases: list[str] = []

    def __init__(self, reasoner: Reasoner | None = None) -> None:
        self.reasoner = reasoner

    def get_agent_card(self) -> AgentCard:
        """Expose the agent's A2A capability card."""

        return AgentCard(
            agent_id=self.agent_id,
            name=self.name,
            role=self.role,
            department=self.department,
            description=self.description,
            capabilities=list(self.capabilities),
            input_schema=dict(self.input_schema),
            output_schema=dict(self.output_schema),
            supported_message_types=list(self.supported_message_types),
            safety_constraints=list(self.safety_constraints),
            resource_dependencies=list(self.resource_dependencies),
            escalation_triggers=list(self.escalation_triggers),
        )

    def can_handle(self, task: A2ATask) -> bool:
        """Return whether this agent can reasonably handle a task."""

        requested = {item.lower() for item in task.requested_capabilities}
        own_capabilities = {item.lower() for item in self.capabilities + self.service_aliases}
        if requested and requested.intersection(own_capabilities):
            return True
        return task.task_type in {"clinical_opinion", "resource_opinion", "step2_agent_call", "mdt_coordination"}

    def handle_task(self, task: A2ATask, context: JsonDict | None = None) -> A2AArtifact:
        """Handle a task and return a structured A2A artifact."""

        context = context or {}
        response = self.generate_opinion(task.patient_context, task.resource_context, context)
        self.validate_response(response)
        return A2AArtifact(
            task_id=task.task_id,
            produced_by=self.agent_id,
            artifact_type=self.artifact_type,
            content=response.to_dict(),
            confidence=response.confidence,
            assumptions=list(response.assumptions),
            risks=list(response.safety_flags + response.contraindications_or_warnings),
            resource_implications=list(response.resource_implications or response.resource_requests),
            required_follow_up=list(response.escalation_criteria + response.discharge_considerations),
        )

    def generate_opinion(
        self,
        patient_context: JsonDict,
        resource_context: JsonDict | None = None,
        context: JsonDict | None = None,
    ) -> ClinicalOpinion:
        """Generate a draft opinion. Subclasses may override this method."""

        context = context or {}
        if self.reasoner:
            reasoned = self.reasoner(patient_context, resource_context, self, context)
            if isinstance(reasoned, ClinicalOpinion):
                return reasoned
            if isinstance(reasoned, dict):
                return ClinicalOpinion(**reasoned)
        return ClinicalOpinion(
            agent_id=self.agent_id,
            department=self.department,
            clinical_summary=f"{self.name} reviewed the available patient context.",
            recommendations=["Draft recommendation requires responsible clinician validation."],
            contraindications_or_warnings=["Do not treat this draft output as a final medical order."],
            required_diagnostics=[],
            required_treatments=[],
            required_monitoring=[],
            resource_requests=[],
            estimated_timeline=["Timing to be agreed in MDT discussion."],
            escalation_criteria=list(self.escalation_triggers),
            discharge_considerations=[],
            confidence=0.5,
            assumptions=["No specialist reasoner was configured for this agent."],
            safety_flags=[],
        )

    def validate_response(self, response: ClinicalOpinion) -> None:
        """Validate the minimum safety and serialisation contract."""

        if response.agent_id != self.agent_id:
            raise ValueError(f"{self.agent_id} produced response for {response.agent_id}")
        if not 0.0 <= response.confidence <= 1.0:
            raise ValueError(f"{self.agent_id} confidence must be between 0 and 1")
        if "requires_clinician_validation" not in response.validation_status:
            raise ValueError(f"{self.agent_id} response must require clinician validation")
        if response.assumptions is None:
            raise ValueError(f"{self.agent_id} response must include assumptions")
        response.to_dict()


class ClinicalDepartmentAgent(BaseAgent):
    """Generic clinical department agent with department-specific metadata."""

    focus_areas: list[str] = []
    default_diagnostics: list[str] = []
    default_treatments: list[str] = []
    default_monitoring: list[str] = []
    default_discharge_considerations: list[str] = []
    related_departments: list[str] = []

    def generate_opinion(
        self,
        patient_context: JsonDict,
        resource_context: JsonDict | None = None,
        context: JsonDict | None = None,
    ) -> ClinicalOpinion:
        """Generate a structured draft clinical opinion."""

        context = context or {}
        if self.reasoner:
            reasoned = self.reasoner(patient_context, resource_context, self, context)
            if isinstance(reasoned, ClinicalOpinion):
                return reasoned
            if isinstance(reasoned, dict):
                return ClinicalOpinion(**reasoned)

        summary = extract_patient_summary(patient_context)
        text = context_to_text(patient_context)
        urgency_flags = []
        if detect_high_severity(patient_context, context.get("identified_services")):
            urgency_flags.append("High-acuity signal present; confirm escalation level and senior review timing.")

        diagnostics = list(self.default_diagnostics)
        if "infection" in text or "sepsis" in text or "antibiotic" in text:
            diagnostics.extend(["Review cultures, inflammatory markers, renal function, and antimicrobial plan."])
        if "renal" in text or "aki" in text:
            diagnostics.extend(["Check renal function trend and medicine dose adjustments."])
        diagnostics = _dedupe(diagnostics)

        recommendations = [
            f"Draft {self.department} assessment of pathway relevance and immediate risk.",
            "Confirm recommendations with the responsible consultant or registrar before implementation.",
        ]
        recommendations.extend(f"Consider {area}." for area in self.focus_areas[:4])

        warnings = ["Draft output only; requires clinician validation before orders or discharge decisions."]
        if any(term in text for term in ["renal", "aki", "egfr"]):
            warnings.append("Review nephrotoxic and renally cleared medicines if renal impairment is present.")
        if any(term in text for term in ["anticoag", "warfarin", "doac", "enoxaparin"]):
            warnings.append("Check bleeding risk, renal dosing, and procedural timing for anticoagulation.")

        timeline = ["Initial opinion during admission work-up; refine timing in MDT discussion."]
        if detect_theatre_need(patient_context, context.get("identified_services")):
            timeline.append("If surgery is planned, align diagnostics, consent, anaesthetic review, bed, and theatre slot.")

        return ClinicalOpinion(
            agent_id=self.agent_id,
            department=self.department,
            clinical_summary=f"{self.name} draft review: {summary}",
            recommendations=_dedupe(recommendations),
            contraindications_or_warnings=_dedupe(warnings),
            required_diagnostics=diagnostics,
            required_treatments=_dedupe(self.default_treatments),
            required_monitoring=_dedupe(self.default_monitoring),
            resource_requests=list(self.resource_dependencies),
            estimated_timeline=timeline,
            escalation_criteria=_dedupe(self.escalation_triggers + urgency_flags),
            discharge_considerations=_dedupe(self.default_discharge_considerations),
            confidence=0.62,
            assumptions=[
                "Opinion is based on the supplied DiagnosedPatientInput only.",
                "Recommendations are draft clinical decision support and require clinician validation.",
            ],
            safety_flags=urgency_flags,
            resource_implications=list(self.resource_dependencies),
            dependencies_on_other_departments=list(self.related_departments),
            metadata={"agent_role": self.role, "focus_areas": list(self.focus_areas)},
        )


class ResourceDepartmentAgent(BaseAgent):
    """Generic resource agent that works with optional ResourceStateInput."""

    artifact_type = "resource_opinion"
    required_resource_types: list[str] = []
    feasible_alternatives: list[str] = []

    def generate_opinion(
        self,
        patient_context: JsonDict,
        resource_context: JsonDict | None = None,
        context: JsonDict | None = None,
    ) -> ClinicalOpinion:
        """Generate a resource feasibility opinion from optional resource data."""

        context = context or {}
        if self.reasoner:
            reasoned = self.reasoner(patient_context, resource_context, self, context)
            if isinstance(reasoned, ClinicalOpinion):
                return reasoned
            if isinstance(reasoned, dict):
                return ClinicalOpinion(**reasoned)

        department_state = ResourceStateAdapter.get_department_state(resource_context, self.department)
        assumptions = [
            "ResourceStateInput is missing or does not contain this department; response uses fallback assumptions.",
            "Estimated waits and capacity must be replaced by live operational data before clinical use.",
        ]
        confidence = 0.35
        availability_text = "Current capacity unknown."
        waiting_time = "Waiting time unknown; use local escalation policy for urgent cases."
        constraints: list[str] = []
        if department_state is not None:
            assumptions = ["Resource opinion uses supplied resource_context where available."]
            confidence = 0.68
            availability_text = self._format_availability(department_state)
            waiting_time = self._format_waiting_time(department_state)
            constraints = [constraint.description for constraint in department_state.constraints if constraint.description]

        resource_requests = list(self.required_resource_types or self.resource_dependencies)
        recommendations = [
            f"Check {self.department} capacity before committing pathway timing.",
            f"Current or assumed capacity: {availability_text}",
            f"Estimated waiting time: {waiting_time}",
        ]
        if self.feasible_alternatives:
            recommendations.append("Feasible alternatives: " + "; ".join(self.feasible_alternatives))

        safety_flags = []
        if department_state is None:
            safety_flags.append(f"{self.department} live capacity unavailable; timeline confidence is reduced.")
        if constraints:
            safety_flags.extend(f"Resource constraint: {constraint}" for constraint in constraints)

        return ClinicalOpinion(
            agent_id=self.agent_id,
            department=self.department,
            clinical_summary=f"{self.name} resource review for requested pathway support.",
            recommendations=recommendations,
            contraindications_or_warnings=[
                "Do not assume capacity without live operational confirmation.",
                "Escalate unsafe delay to site management and responsible clinical team.",
            ],
            required_diagnostics=[],
            required_treatments=[],
            required_monitoring=["Track waiting time, slot allocation, staffing, and bed impact until completed."],
            resource_requests=resource_requests,
            estimated_timeline=[waiting_time],
            escalation_criteria=list(self.escalation_triggers or ["Escalate if resource delay creates clinical risk."]),
            discharge_considerations=[],
            confidence=confidence,
            assumptions=assumptions,
            safety_flags=_dedupe(safety_flags),
            resource_implications=resource_requests + constraints,
            dependencies_on_other_departments=list(self.related_departments if hasattr(self, "related_departments") else []),
            metadata={
                "resource_state_available": department_state is not None,
                "required_resource_types": resource_requests,
                "feasible_alternatives": list(self.feasible_alternatives),
            },
        )

    @staticmethod
    def _format_availability(department_state: DepartmentResourceState) -> str:
        if not department_state.availability:
            return "No explicit availability entries supplied."
        parts = []
        for item in department_state.availability[:5]:
            quantity = f"{item.quantity} {item.unit or ''}".strip() if item.quantity is not None else "quantity unknown"
            parts.append(f"{item.resource_type}: {item.status}, {quantity}")
        return "; ".join(parts)

    @staticmethod
    def _format_waiting_time(department_state: DepartmentResourceState) -> str:
        if not department_state.waiting_times:
            return "No explicit waiting time supplied."
        return "; ".join(
            f"{item.resource_type}: {item.estimated_wait}{' ' + item.unit if item.unit else ''}"
            for item in department_state.waiting_times[:5]
        )


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        normalised = re.sub(r"\s+", " ", str(value).strip())
        if normalised and normalised not in seen:
            seen.add(normalised)
            result.append(normalised)
    return result
