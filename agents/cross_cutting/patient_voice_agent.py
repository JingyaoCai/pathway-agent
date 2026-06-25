"""Patient voice and shared-decision agent."""

from __future__ import annotations

from agents.core.a2a_protocol import ClinicalOpinion, JsonDict
from agents.core.base_agent import BaseAgent, extract_patient_summary


class PatientVoiceAgent(BaseAgent):
    """Surfaces patient-centred concerns for MDT discussion."""

    agent_id = "patient_voice_agent"
    name = "Patient Voice Agent"
    department = "Patient Voice"
    role = "cross_cutting_patient_advocate"
    description = "Identifies patient-centred questions, preferences, communication needs, and discharge concerns."
    capabilities = ["patient_voice", "shared_decision_making", "communication_needs", "discharge_safety"]
    service_aliases = ["patient voice", "patient preferences", "shared decision", "communication"]
    escalation_triggers = [
        "Escalate if capacity, consent, communication support, safeguarding, or family/carer conflict is unresolved.",
    ]

    def generate_opinion(
        self,
        patient_context: JsonDict,
        resource_context: JsonDict | None = None,
        context: JsonDict | None = None,
    ) -> ClinicalOpinion:
        """Generate patient-centred MDT prompts from minimal context."""

        return ClinicalOpinion(
            agent_id=self.agent_id,
            department=self.department,
            clinical_summary=f"Patient-centred review for: {extract_patient_summary(patient_context)}",
            recommendations=[
                "Confirm the patient understands the draft pathway, expected timings, risks, and alternatives.",
                "Check pain, anxiety, communication needs, carer responsibilities, and practical discharge constraints.",
                "Document consent or shared-decision discussions before procedures or major treatment changes.",
            ],
            contraindications_or_warnings=[
                "Do not assume preferences, capacity, or social support from diagnosis alone.",
            ],
            required_diagnostics=[],
            required_treatments=[],
            required_monitoring=["Monitor patient concerns and barriers through each MDT iteration."],
            resource_requests=["interpreter or communication support if required", "family/carer meeting if required"],
            estimated_timeline=["Patient-centred checks should occur before irreversible treatment and before discharge."],
            escalation_criteria=list(self.escalation_triggers),
            discharge_considerations=[
                "Confirm transport, home support, medicines understanding, safety-netting, and follow-up access.",
            ],
            confidence=0.55,
            assumptions=[
                "Patient preferences are not directly available in the current DiagnosedPatientInput.",
                "This is a draft prompt set for clinicians to verify with the patient.",
            ],
            safety_flags=[],
            resource_implications=["communication support may be required", "family/carer discussion time may be required"],
        )
