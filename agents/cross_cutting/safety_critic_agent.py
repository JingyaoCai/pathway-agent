"""Safety critic agent for Step 2 MDT outputs."""

from __future__ import annotations

from agents.core.a2a_protocol import ClinicalOpinion, JsonDict
from agents.core.base_agent import BaseAgent, context_to_text, detect_high_severity, detect_theatre_need


class SafetyCriticAgent(BaseAgent):
    """Checks draft MDT opinions for safety risks and missing safeguards."""

    agent_id = "safety_critic_agent"
    name = "Safety Critic Agent"
    department = "Clinical Safety"
    role = "cross_cutting_safety_critic"
    description = "Reviews missing diagnostics, unsafe delay, resource mismatch, medication risk, and discharge safety."
    capabilities = [
        "safety_review",
        "clinical_risk",
        "unsafe_delay_check",
        "medication_safety",
        "discharge_safety",
        "resource_safety",
    ]
    service_aliases = ["safety", "safety critic", "clinical safety", "risk"]
    escalation_triggers = [
        "Escalate any safety-critical missing diagnostic, unsafe delay, or care-level mismatch.",
        "Escalate medication risk involving antimicrobials, anticoagulation, insulin, opioids, or renal impairment.",
    ]

    def generate_opinion(
        self,
        patient_context: JsonDict,
        resource_context: JsonDict | None = None,
        context: JsonDict | None = None,
    ) -> ClinicalOpinion:
        """Generate safety critique from patient context and collected artifacts."""

        context = context or {}
        artifacts = context.get("artifacts", [])
        identified_services = context.get("identified_services", [])
        combined_text = context_to_text(patient_context) + " " + " ".join(
            str(artifact.get("content", "")).lower() for artifact in artifacts
        )
        flags: list[str] = []

        if detect_high_severity(patient_context, identified_services) and "critical_care" not in combined_text and "critical care" not in combined_text:
            flags.append("High-acuity signals present without clear critical care review artifact.")
        if detect_theatre_need(patient_context, identified_services) and "theatre" not in combined_text:
            flags.append("Operative/theatre signal present without clear theatre capacity review.")
        if ("antibiotic" in combined_text or "antimicrobial" in combined_text or "sepsis" in combined_text) and "culture" not in combined_text:
            flags.append("Antimicrobial pathway may be missing culture/source-control diagnostic check.")
        if ("renal" in combined_text or "aki" in combined_text or "egfr" in combined_text) and not any(
            term in combined_text for term in ["renal dosing", "nephrotoxic", "dose adjustment"]
        ):
            flags.append("Renal impairment signal present; medicine dosing/nephrotoxic review must be explicit.")
        if any(term in combined_text for term in ["warfarin", "doac", "anticoagulation", "enoxaparin"]) and "bleeding" not in combined_text and "procedure" not in combined_text:
            flags.append("Anticoagulation/high bleeding-risk review should be explicit when relevant.")
        if "discharge" in combined_text and not any(
            term in combined_text for term in ["follow-up", "care package", "transport", "tto", "medicines"]
        ):
            flags.append("Discharge discussion appears incomplete; confirm medicines, follow-up, transport, and care needs.")

        low_confidence_resource = [
            artifact.get("produced_by")
            for artifact in artifacts
            if artifact.get("artifact_type") == "resource_opinion" and artifact.get("confidence", 1.0) < 0.5
        ]
        if low_confidence_resource:
            flags.append("Low-confidence resource assumptions: " + ", ".join(str(item) for item in low_confidence_resource))

        return ClinicalOpinion(
            agent_id=self.agent_id,
            department=self.department,
            clinical_summary=f"Safety review of {len(artifacts)} draft artifact(s).",
            recommendations=[
                "Route safety flags into MDT discussion before generating final TreatmentPlan, CarePlan, ResourceManagementPlan, or schedule.",
                "All clinical recommendations remain draft and require responsible clinician validation.",
            ],
            contraindications_or_warnings=flags or ["No automated safety blocker detected; senior clinician validation remains mandatory."],
            required_diagnostics=[
                "Confirm all critical diagnostics required for time-critical decisions are ordered, resulted, and reviewed.",
            ],
            required_treatments=[],
            required_monitoring=[
                "Monitor for unsafe delay, care-level mismatch, medication toxicity, and discharge readiness.",
            ],
            resource_requests=["live resource verification for time-critical or high-acuity actions"],
            estimated_timeline=["Safety flags must be resolved before final pathway sign-off."],
            escalation_criteria=list(self.escalation_triggers),
            discharge_considerations=[
                "Do not discharge until clinical stability, medicines, follow-up, social/community support, and safety-netting are confirmed.",
            ],
            confidence=0.64,
            assumptions=[
                "Safety review is rule-based and limited to supplied context and artifacts.",
                "No single agent output is sufficient for final clinical decision-making.",
            ],
            safety_flags=flags,
            resource_implications=["safety flags may alter bed, theatre, ICU/HDU, diagnostic, or discharge timing"],
            metadata={"safety_flag_count": len(flags)},
        )
