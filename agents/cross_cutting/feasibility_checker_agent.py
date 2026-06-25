"""Feasibility checker agent for pathway actions."""

from __future__ import annotations

from agents.core.a2a_protocol import ClinicalOpinion, JsonDict
from agents.core.base_agent import BaseAgent


class FeasibilityCheckerAgent(BaseAgent):
    """Checks whether draft pathway actions have resource and ownership support."""

    agent_id = "feasibility_checker_agent"
    name = "Feasibility Checker Agent"
    department = "MDT Governance"
    role = "cross_cutting_feasibility_checker"
    description = "Checks whether recommendations have matching resources, timing assumptions, and escalation paths."
    capabilities = ["feasibility_checking", "resource_feasibility", "timeline_risk", "mdt_governance"]
    service_aliases = ["feasibility", "resource feasibility", "timeline risk"]
    escalation_triggers = ["Escalate infeasible or unsafe pathway actions to MDT coordinator and hospital operations."]

    def generate_opinion(
        self,
        patient_context: JsonDict,
        resource_context: JsonDict | None = None,
        context: JsonDict | None = None,
    ) -> ClinicalOpinion:
        """Generate a feasibility check from collected artifacts."""

        artifacts = context.get("artifacts", []) if context else []
        resource_artifacts = [
            artifact for artifact in artifacts if artifact.get("artifact_type") == "resource_opinion"
        ]
        flags = []
        if not resource_artifacts:
            flags.append("No resource artifact available for feasibility check.")
        for artifact in resource_artifacts:
            content = artifact.get("content", {})
            if content.get("confidence", 1.0) < 0.5:
                flags.append(f"Low-confidence resource opinion from {artifact.get('produced_by')}.")

        return ClinicalOpinion(
            agent_id=self.agent_id,
            department=self.department,
            clinical_summary=f"Feasibility check reviewed {len(artifacts)} artifact(s), including {len(resource_artifacts)} resource artifact(s).",
            recommendations=[
                "Confirm each time-critical action has a named owner, resource, location, and fallback.",
                "Route low-confidence resource assumptions into the MDT discussion loop.",
            ],
            contraindications_or_warnings=flags or ["No automated feasibility blocker detected."],
            required_diagnostics=[],
            required_treatments=[],
            required_monitoring=["Monitor resource-dependent pathway steps until completed."],
            resource_requests=["live resource confirmation for low-confidence steps"],
            estimated_timeline=["Feasibility confirmation should precede final schedule generation."],
            escalation_criteria=list(self.escalation_triggers),
            discharge_considerations=["Discharge milestones require resources, medicines, transport, and follow-up to be confirmed."],
            confidence=0.6,
            assumptions=[
                "Feasibility check uses available artifacts and optional resource_context only.",
                "Live operational confirmation is still required.",
            ],
            safety_flags=flags,
            resource_implications=["resource confirmation required where confidence is low"],
            metadata={"resource_artifact_count": len(resource_artifacts)},
        )
