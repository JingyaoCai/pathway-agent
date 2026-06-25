"""Timeline scaffold agent for MDT Step 2."""

from __future__ import annotations

from .a2a_protocol import ClinicalOpinion, JsonDict
from .base_agent import BaseAgent, detect_high_severity, detect_theatre_need


class TimelineGeneratorAgent(BaseAgent):
    """Builds a draft timeline scaffold from Step 2 context."""

    agent_id = "timeline_generator_agent"
    name = "Timeline Generator Agent"
    department = "Core Coordination"
    role = "timeline_scaffold"
    description = "Produces a non-final timeline scaffold for later MDT reconciliation and schedule generation."
    capabilities = ["timeline_generation", "pathway_schedule_scaffold", "dependency_ordering"]
    service_aliases = ["timeline", "schedule", "pathway schedule"]
    escalation_triggers = ["Escalate when time-critical dependencies lack resources or owners."]

    def generate_opinion(
        self,
        patient_context: JsonDict,
        resource_context: JsonDict | None = None,
        context: JsonDict | None = None,
    ) -> ClinicalOpinion:
        """Generate a draft timeline scaffold."""

        context = context or {}
        services = list(context.get("identified_services", []))
        timeline = [
            "T0: confirm patient summary, acuity, responsible team, and immediate safety actions.",
            "T0-4h: complete urgent diagnostics and specialty/resource calls required by identified services.",
            "Same day: reconcile clinical opinions, resource constraints, and safety flags in MDT loop.",
            "Before discharge: confirm criteria, medicines, follow-up, care needs, and safety-netting.",
        ]
        if detect_high_severity(patient_context, services):
            timeline.insert(1, "Immediate: confirm ICU/HDU/critical care outreach need and care-level match.")
        if detect_theatre_need(patient_context, services):
            timeline.insert(2, "Before operation: align surgical decision, anaesthetic review, theatre slot, antibiotics/VTE plan, and post-op bed.")

        return ClinicalOpinion(
            agent_id=self.agent_id,
            department=self.department,
            clinical_summary="Draft non-final inpatient pathway timeline scaffold.",
            recommendations=[
                "Use specialty and resource artifacts to convert this scaffold into TimeSpecificPathwaySchedule later.",
                "Do not finalise times until safety flags and resource constraints are resolved.",
            ],
            contraindications_or_warnings=[
                "This scaffold is not a final schedule and must not override clinical prioritisation.",
            ],
            required_diagnostics=[],
            required_treatments=[],
            required_monitoring=["Track dependency completion and unsafe delays."],
            resource_requests=["live timing inputs from bed management, diagnostics, theatre, and discharge services"],
            estimated_timeline=timeline,
            escalation_criteria=list(self.escalation_triggers),
            discharge_considerations=["Discharge timing requires confirmed clinical criteria and community/resource readiness."],
            confidence=0.56,
            assumptions=[
                "Timeline is generic because final resource data and MDT reconciliation are not yet complete.",
                "All timeline items require responsible clinician validation.",
            ],
            safety_flags=[],
            resource_implications=["Final schedule depends on live capacity and MDT conflict resolution."],
            metadata={"identified_services": services},
        )
