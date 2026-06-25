"""Hospital-wide resource manager agent."""

from __future__ import annotations

from agents.core.a2a_protocol import ClinicalOpinion, JsonDict
from agents.core.base_agent import ResourceDepartmentAgent
from agents.core.resource_models import ResourceStateAdapter


class HospitalResourceManagerAgent(ResourceDepartmentAgent):
    """Reviews whole-hospital resource implications for the proposed pathway."""

    agent_id = "hospital_resource_manager_agent"
    name = "Hospital Resource Manager Agent"
    department = "Hospital Operations"
    role = "cross_cutting_resource_manager"
    description = "Aggregates bed, staff, diagnostic, theatre, transfer, and discharge resource constraints."
    capabilities = [
        "hospital_resource_management",
        "resource_assessment",
        "capacity",
        "bed_management",
        "theatre_capacity",
        "diagnostic_capacity",
        "discharge_capacity",
    ]
    service_aliases = ["resources", "hospital resources", "capacity", "operations", "site team"]
    resource_dependencies = [
        "bed availability",
        "ICU/HDU capacity",
        "theatre slots",
        "staff availability",
        "diagnostic capacity",
        "waiting times",
        "discharge/community capacity",
    ]
    required_resource_types = resource_dependencies
    feasible_alternatives = [
        "site escalation and prioritisation huddle",
        "inter-site transfer if clinically appropriate",
        "specialty outlier with inreach when safe",
        "community or virtual ward only when discharge criteria are met",
    ]
    escalation_triggers = [
        "Escalate when resource mismatch creates unsafe delay or inappropriate care level.",
        "Escalate if ICU/theatre/bed capacity blocks time-critical treatment.",
    ]

    def generate_opinion(
        self,
        patient_context: JsonDict,
        resource_context: JsonDict | None = None,
        context: JsonDict | None = None,
    ) -> ClinicalOpinion:
        """Generate a hospital-wide operational feasibility opinion."""

        normalised = ResourceStateAdapter.normalize(resource_context)
        if normalised is None:
            return super().generate_opinion(patient_context, resource_context, context)

        departments = sorted(state.department for state in normalised.departments.values())
        constraints = []
        for state in normalised.departments.values():
            constraints.extend(
                f"{state.department}: {constraint.description}"
                for constraint in state.constraints
                if constraint.description
            )
        waiting = []
        for state in normalised.departments.values():
            waiting.extend(
                f"{state.department} {item.resource_type}: {item.estimated_wait}{' ' + item.unit if item.unit else ''}"
                for item in state.waiting_times
            )

        return ClinicalOpinion(
            agent_id=self.agent_id,
            department=self.department,
            clinical_summary=f"Hospital resource state received for {len(departments)} department(s).",
            recommendations=[
                "Run site-level check against required bed, diagnostics, theatre, staffing, transfer, and discharge capacity.",
                "Use live operational data before finalising pathway timing.",
                "Departments represented in resource context: " + (", ".join(departments) if departments else "none"),
            ],
            contraindications_or_warnings=[
                "Do not schedule a pathway step unless the receiving area can meet monitoring and staffing requirements.",
                "Operational feasibility does not replace clinical prioritisation.",
            ],
            required_diagnostics=[],
            required_treatments=[],
            required_monitoring=[
                "Track resource bottlenecks through MDT loop until all time-critical steps have named owners.",
            ],
            resource_requests=list(self.required_resource_types),
            estimated_timeline=waiting[:10] or ["No explicit waiting times supplied in resource_context."],
            escalation_criteria=list(self.escalation_triggers),
            discharge_considerations=[
                "Confirm discharge and community resources before using discharge assumptions to release beds.",
            ],
            confidence=0.72,
            assumptions=["Resource opinion uses supplied resource_context; missing departments remain unknown."],
            safety_flags=[f"Hospital resource constraint: {item}" for item in constraints[:10]],
            resource_implications=list(self.required_resource_types) + constraints,
            metadata={"hospital_site": normalised.hospital_site, "departments": departments},
        )
