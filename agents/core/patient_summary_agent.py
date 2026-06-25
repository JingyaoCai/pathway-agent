"""Patient summary agent for MDT Step 2."""

from __future__ import annotations

from .a2a_protocol import ClinicalOpinion, JsonDict
from .base_agent import BaseAgent, extract_patient_summary


class PatientSummaryAgent(BaseAgent):
    """Creates a minimal structured summary for downstream MDT agents."""

    agent_id = "patient_summary_agent"
    name = "Patient Summary Agent"
    department = "Core Coordination"
    role = "patient_summary"
    description = "Summarises DiagnosedPatientInput without introducing direct patient-identification logic."
    capabilities = ["patient_summary", "case_summary", "mdt_context"]
    service_aliases = ["summary", "patient summary", "case summary"]
    escalation_triggers = ["Escalate if critical clinical context is missing or internally inconsistent."]

    def generate_opinion(
        self,
        patient_context: JsonDict,
        resource_context: JsonDict | None = None,
        context: JsonDict | None = None,
    ) -> ClinicalOpinion:
        """Generate a structured patient summary opinion."""

        summary = extract_patient_summary(patient_context)
        return ClinicalOpinion(
            agent_id=self.agent_id,
            department=self.department,
            clinical_summary=summary,
            recommendations=[
                "Use this summary as shared MDT context; verify source data before clinical action.",
                "Keep final pathway generation separate from individual specialty opinions.",
            ],
            contraindications_or_warnings=[
                "Summary omits direct patient-identifying details and may miss information outside the supplied JSON.",
            ],
            required_diagnostics=[],
            required_treatments=[],
            required_monitoring=[],
            resource_requests=[],
            estimated_timeline=["Summary should be available before specialty calls are interpreted."],
            escalation_criteria=list(self.escalation_triggers),
            discharge_considerations=[],
            confidence=0.7,
            assumptions=["Summary is derived from supplied DiagnosedPatientInput only."],
            safety_flags=[],
            metadata={"identified_services": list((context or {}).get("identified_services", []))},
        )
