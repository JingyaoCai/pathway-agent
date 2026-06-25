"""MDT coordinator agent."""

from __future__ import annotations

from .a2a_protocol import ClinicalOpinion, JsonDict
from .base_agent import BaseAgent


class MDTCoordinatorAgent(BaseAgent):
    """Coordinates the structure of the MDT discussion loop."""

    agent_id = "mdt_coordinator_agent"
    name = "MDT Coordinator Agent"
    department = "Core Coordination"
    role = "mdt_coordinator"
    description = "Defines participants, agenda, unresolved questions, and governance for the MDT loop."
    capabilities = ["mdt_coordination", "discussion_loop", "agenda_setting", "governance"]
    service_aliases = ["mdt", "coordination", "discussion loop"]
    escalation_triggers = ["Escalate unresolved safety-critical questions to the responsible consultant."]

    def generate_opinion(
        self,
        patient_context: JsonDict,
        resource_context: JsonDict | None = None,
        context: JsonDict | None = None,
    ) -> ClinicalOpinion:
        """Generate MDT coordination structure."""

        context = context or {}
        services = list(context.get("identified_services", []))
        return ClinicalOpinion(
            agent_id=self.agent_id,
            department=self.department,
            clinical_summary=f"MDT loop should coordinate {len(services)} identified service(s).",
            recommendations=[
                "Open MDT loop with patient summary, specialty opinions, resource opinions, safety critique, and conflict list.",
                "Assign owner, deadline, dependency, and escalation route for each unresolved pathway action.",
                "Keep final TreatmentPlan, CarePlan, ResourceManagementPlan, and schedule generation under coordinator/orchestrator control.",
            ],
            contraindications_or_warnings=[
                "Do not allow a single specialty opinion to become the final pathway without MDT reconciliation.",
            ],
            required_diagnostics=[],
            required_treatments=[],
            required_monitoring=["Track unanswered questions, safety flags, and resource constraints across MDT iterations."],
            resource_requests=["MDT participant availability", "live operational resource confirmation"],
            estimated_timeline=["MDT loop should run after Step 2 agent calls and before final pathway scheduling."],
            escalation_criteria=list(self.escalation_triggers),
            discharge_considerations=[
                "Discharge planning should be represented early when length of stay or care needs may be affected.",
            ],
            confidence=0.66,
            assumptions=[
                "Identified services are supplied by Step 1 and may require reconciliation.",
                "Clinical content remains draft pending responsible clinician validation.",
            ],
            safety_flags=[],
            resource_implications=["MDT coordination time and relevant specialty availability are required."],
            metadata={"identified_services": services},
        )
