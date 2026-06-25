"""Conflict checker agent for MDT outputs."""

from __future__ import annotations

from agents.core.a2a_protocol import ClinicalOpinion, JsonDict
from agents.core.base_agent import BaseAgent


class ConflictCheckerAgent(BaseAgent):
    """Detects obvious contradictions between draft agent opinions."""

    agent_id = "conflict_checker_agent"
    name = "Conflict Checker Agent"
    department = "MDT Governance"
    role = "cross_cutting_conflict_checker"
    description = "Checks draft opinions for unresolved cross-specialty conflicts."
    capabilities = ["conflict_checking", "mdt_governance", "recommendation_reconciliation"]
    service_aliases = ["conflict", "governance", "reconciliation"]
    escalation_triggers = ["Escalate unresolved conflicts to MDT coordinator and responsible consultant."]

    def generate_opinion(
        self,
        patient_context: JsonDict,
        resource_context: JsonDict | None = None,
        context: JsonDict | None = None,
    ) -> ClinicalOpinion:
        """Generate a conflict check from collected artifacts."""

        artifacts = context.get("artifacts", []) if context else []
        text = " ".join(str(artifact.get("content", artifact)).lower() for artifact in artifacts)
        conflicts = []
        if "nil by mouth" in text and "oral intake" in text:
            conflicts.append("Potential conflict between nil by mouth status and oral intake/diet recommendations.")
        if "anticoagulation" in text and ("bleeding" in text or "theatre" in text):
            conflicts.append("Anticoagulation timing may conflict with bleeding/procedure risk and needs senior reconciliation.")
        if "discharge" in text and ("unsafe discharge" in text or "no bed" in text):
            conflicts.append("Discharge pathway appears unresolved or resource-driven rather than clinically confirmed.")

        return ClinicalOpinion(
            agent_id=self.agent_id,
            department=self.department,
            clinical_summary=f"Conflict check reviewed {len(artifacts)} artifact(s).",
            recommendations=[
                "Resolve all material conflicts in MDT loop before timeline generation.",
                "Assign a named clinical owner for each unresolved conflict.",
            ],
            contraindications_or_warnings=conflicts or ["No obvious automated conflict detected; human MDT review remains required."],
            required_diagnostics=[],
            required_treatments=[],
            required_monitoring=["Track unresolved conflicts until closed."],
            resource_requests=[],
            estimated_timeline=["Conflict resolution should occur before final pathway sign-off."],
            escalation_criteria=list(self.escalation_triggers),
            discharge_considerations=["Do not discharge with unresolved safety-critical specialty conflict."],
            confidence=0.58,
            assumptions=[
                "Conflict detection is rule-based and limited to supplied artifacts.",
                "Absence of detected conflict does not prove clinical consistency.",
            ],
            safety_flags=conflicts,
            metadata={"unresolved_conflicts": conflicts},
        )
