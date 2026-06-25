"""Orchestrator agent and Step_2_Call_Relevant_Agents implementation."""

from __future__ import annotations

from collections import OrderedDict
from typing import Any

from .a2a_protocol import A2AMessage, A2ATask, ClinicalOpinion, JsonDict, Step2AgentCallResult
from .agent_registry import AgentRegistry, build_default_agent_registry, normalise_token
from .base_agent import BaseAgent, detect_high_severity, detect_theatre_need
from .resource_models import ResourceStateAdapter


def coerce_identified_services(identified_services: list[Any] | tuple[Any, ...] | None) -> list[str]:
    """Coerce Step 1 service output into service-name strings."""

    services: list[str] = []
    for item in identified_services or []:
        if isinstance(item, str):
            services.append(item)
        elif isinstance(item, dict):
            for key in ("service", "service_name", "department", "specialty", "name"):
                if item.get(key):
                    services.append(str(item[key]))
                    break
        else:
            services.append(str(item))
    return list(OrderedDict.fromkeys(service for service in services if service))


def extract_service_priority_metadata(identified_services: list[Any] | tuple[Any, ...] | None) -> JsonDict:
    """Extract optional Step 1 acuity/resource signals from service dictionaries."""

    high_priority_values = {"high", "urgent", "immediate", "emergency", "critical", "life_threatening"}
    high_priority = False
    resource_constraint = False
    specialty_relevance: dict[str, str] = {}

    for item in identified_services or []:
        if not isinstance(item, dict):
            continue
        service_name = ""
        for key in ("service", "service_name", "department", "specialty", "name"):
            if item.get(key):
                service_name = str(item[key])
                break
        for key in ("SeverityLevel", "severity_level", "severity", "ClinicalPriority", "clinical_priority", "priority"):
            if str(item.get(key, "")).lower() in high_priority_values:
                high_priority = True
        if item.get("ResourceConstraint") or item.get("resource_constraint") or item.get("resource_constraints"):
            resource_constraint = True
        relevance = item.get("SpecialtyRelevance", item.get("specialty_relevance"))
        if service_name and relevance:
            specialty_relevance[normalise_token(service_name)] = str(relevance)

    return {
        "high_priority": high_priority,
        "resource_constraint": resource_constraint,
        "specialty_relevance": specialty_relevance,
    }


class OrchestratorAgent(BaseAgent):
    """Discovers, calls, and coordinates Step 2 MDT agents through A2A objects."""

    agent_id = "orchestrator_agent"
    name = "Orchestrator Agent"
    department = "Core Coordination"
    role = "orchestrator"
    description = "Selects and calls relevant MDT agents based on identified services and patient/resource context."
    capabilities = ["orchestration", "agent_discovery", "step2_agent_call", "mdt_coordination"]
    service_aliases = ["orchestrator", "step2", "agent call"]
    escalation_triggers = ["Escalate if relevant agent discovery fails for a safety-critical service."]

    CORE_EARLY_AGENT_IDS = (
        "patient_summary_agent",
        "mdt_coordinator_agent",
    )
    CORE_LATE_AGENT_IDS = (
        "timeline_generator_agent",
        "conflict_checker_agent",
        "feasibility_checker_agent",
        "safety_critic_agent",
    )
    HIGH_SEVERITY_AGENT_IDS = (
        "i_c_u_doctor_agent",
        "i_c_u_resource_agent",
        "critical_care_consultant_agent",
        "critical_care_resource_agent",
        "critical_care_nurse_agent",
        "critical_care_nursing_resource_agent",
        "bed_manager_agent",
    )
    THEATRE_AGENT_IDS = (
        "anaesthetist_agent",
        "anaesthetics_resource_agent",
        "theatre_coordinator_agent",
        "theatre_resource_agent",
        "perioperative_care_agent",
        "bed_manager_agent",
    )
    TRANSFER_AGENT_IDS = ("bed_manager_agent",)

    def __init__(self, registry: AgentRegistry | None = None) -> None:
        super().__init__()
        self.registry = registry or build_default_agent_registry()

    def can_handle(self, task: A2ATask) -> bool:
        """The orchestrator handles Step 2 agent-call tasks."""

        return task.task_type in {"step2_agent_call", "orchestration"}

    def call_relevant_agents(
        self,
        patient_context: JsonDict,
        identified_services: list[Any] | tuple[Any, ...] | None,
        resource_context: Any | None = None,
    ) -> Step2AgentCallResult:
        """Run Step_2_Call_Relevant_Agents and return a structured result."""

        services = coerce_identified_services(identified_services)
        priority_metadata = extract_service_priority_metadata(identified_services)
        resource_payload = resource_context.to_dict() if hasattr(resource_context, "to_dict") else resource_context
        resource_state = ResourceStateAdapter.normalize(resource_payload)
        high_severity = detect_high_severity(patient_context, services) or bool(priority_metadata["high_priority"])
        theatre_need = detect_theatre_need(patient_context, services)
        transfer_need = self._detect_transfer_need(patient_context, services)
        has_resource_constraints = self._has_resource_constraints(resource_payload) or bool(priority_metadata["resource_constraint"])
        priority = "urgent" if high_severity or theatre_need else "routine"

        task = A2ATask(
            task_type="step2_agent_call",
            patient_context=patient_context,
            resource_context=resource_payload,
            requested_capabilities=services,
            priority=priority,
            metadata={
                "identified_services": services,
                "high_severity_detected": high_severity,
                "theatre_need_detected": theatre_need,
                "transfer_need_detected": transfer_need,
                "resource_context_available": resource_state is not None,
                "step1_priority_metadata": priority_metadata,
            },
        )
        task.mark_in_progress()

        selected = self._select_agents(
            services=services,
            high_severity=high_severity,
            theatre_need=theatre_need,
            transfer_need=transfer_need,
            resource_context_available=resource_state is not None,
            has_resource_constraints=has_resource_constraints,
        )
        selected_ids = set(selected)

        skipped = [
            {
                "agent_id": agent.agent_id,
                "name": agent.name,
                "reason": "No matching Step 1 service, acuity trigger, theatre/transfer trigger, or mandatory safety/resource role.",
            }
            for agent in self.registry.all_agents()
            if agent.agent_id not in selected_ids
        ]

        messages: list[JsonDict] = []
        artifacts: list[JsonDict] = []
        clinical_opinions: list[JsonDict] = []
        resource_opinions: list[JsonDict] = []

        early_ids = [
            agent_id
            for agent_id in selected
            if agent_id not in self.CORE_LATE_AGENT_IDS
        ]
        late_ids = [
            agent_id
            for agent_id in self.CORE_LATE_AGENT_IDS
            if agent_id in selected_ids
        ]

        for agent_id in [*early_ids, *late_ids]:
            agent = self.registry.get(agent_id)
            if agent is None:
                skipped.append({"agent_id": agent_id, "reason": "Agent id was selected but not registered."})
                continue
            if not agent.can_handle(task):
                skipped.append({"agent_id": agent_id, "name": agent.name, "reason": "Agent declined task capability."})
                continue
            context = {
                "identified_services": services,
                "high_severity_detected": high_severity,
                "theatre_need_detected": theatre_need,
                "transfer_need_detected": transfer_need,
                "artifacts": list(artifacts),
                "clinical_opinions": list(clinical_opinions),
                "resource_opinions": list(resource_opinions),
            }
            messages.append(
                A2AMessage(
                    sender_agent_id=self.agent_id,
                    receiver_agent_id=agent.agent_id,
                    task_id=task.task_id,
                    message_type="task.request",
                    payload={
                        "task": task.to_dict(),
                        "requested_output": "ClinicalOpinion",
                        "identified_services": services,
                    },
                    metadata={"priority": priority},
                ).to_dict()
            )
            artifact = agent.handle_task(task, context=context).to_dict()
            artifacts.append(artifact)
            messages.append(
                A2AMessage(
                    sender_agent_id=agent.agent_id,
                    receiver_agent_id=self.agent_id,
                    task_id=task.task_id,
                    message_type="artifact.response",
                    payload={"artifact_id": artifact["artifact_id"], "artifact_type": artifact["artifact_type"]},
                    metadata={"confidence": artifact["confidence"]},
                ).to_dict()
            )
            content = artifact["content"]
            if artifact["artifact_type"] == "resource_opinion" or "resource" in str(content.get("metadata", {})).lower():
                resource_opinions.append(content)
            else:
                clinical_opinions.append(content)

        task.mark_completed()

        safety_flags = self._collect_safety_flags(artifacts)
        unresolved_conflicts = self._collect_unresolved_conflicts(artifacts)
        assumptions = self._collect_assumptions(artifacts)
        selected_cards = self._build_selected_agent_cards(
            selected_ids=list(selected),
            services=services,
            high_severity=high_severity,
            theatre_need=theatre_need,
            transfer_need=transfer_need,
            resource_context_available=resource_state is not None,
            has_resource_constraints=has_resource_constraints,
            priority_metadata=priority_metadata,
        )

        next_payload = {
            "task_id": task.task_id,
            "patient_context": patient_context,
            "resource_context": resource_payload,
            "identified_services": services,
            "participants": selected_cards,
            "artifacts": artifacts,
            "safety_flags": safety_flags,
            "unresolved_conflicts": unresolved_conflicts,
            "assumptions": assumptions,
            "mdt_agenda": [
                "Validate patient summary and current acuity.",
                "Reconcile specialty clinical opinions.",
                "Resolve resource constraints and low-confidence assumptions.",
                "Close safety flags and conflicts.",
                "Prepare inputs for TreatmentPlan, CarePlan, ResourceManagementPlan, and TimeSpecificPathwaySchedule.",
            ],
        }

        return Step2AgentCallResult(
            selected_agents=selected_cards,
            skipped_agents_with_reason=skipped,
            task_id=task.task_id,
            messages=messages,
            artifacts=artifacts,
            clinical_opinions=clinical_opinions,
            resource_opinions=resource_opinions,
            safety_flags=safety_flags,
            unresolved_conflicts=unresolved_conflicts,
            assumptions=assumptions,
            next_step_payload_for_mdt_discussion_loop=next_payload,
        )

    def _build_selected_agent_cards(
        self,
        selected_ids: list[str],
        services: list[str],
        high_severity: bool,
        theatre_need: bool,
        transfer_need: bool,
        resource_context_available: bool,
        has_resource_constraints: bool,
        priority_metadata: JsonDict,
    ) -> list[JsonDict]:
        cards: list[JsonDict] = []
        for agent_id in selected_ids:
            agent = self.registry.get(agent_id)
            if agent is None:
                continue
            card = agent.get_agent_card().to_dict()
            card["selection_priority_score"] = self._agent_priority_score(
                agent=agent,
                services=services,
                high_severity=high_severity,
                theatre_need=theatre_need,
                transfer_need=transfer_need,
                resource_context_available=resource_context_available,
                has_resource_constraints=has_resource_constraints,
                priority_metadata=priority_metadata,
            )
            card["selection_reason"] = self._selection_reason(
                agent=agent,
                services=services,
                high_severity=high_severity,
                theatre_need=theatre_need,
                transfer_need=transfer_need,
                resource_context_available=resource_context_available,
                has_resource_constraints=has_resource_constraints,
            )
            cards.append(card)
        return cards

    def _agent_priority_score(
        self,
        agent: BaseAgent,
        services: list[str],
        high_severity: bool,
        theatre_need: bool,
        transfer_need: bool,
        resource_context_available: bool,
        has_resource_constraints: bool,
        priority_metadata: JsonDict,
    ) -> int:
        score = 50
        if agent.agent_id in self.CORE_EARLY_AGENT_IDS:
            score -= 30
        if agent.agent_id in {"safety_critic_agent", "conflict_checker_agent", "feasibility_checker_agent"}:
            score += 30
        if agent in self.registry.find_for_services(services):
            score -= 15
        if high_severity and agent.agent_id in self.HIGH_SEVERITY_AGENT_IDS:
            score -= 25
        if theatre_need and agent.agent_id in self.THEATRE_AGENT_IDS:
            score -= 20
        if transfer_need and agent.agent_id in self.TRANSFER_AGENT_IDS:
            score -= 15
        if resource_context_available and agent.agent_id == "hospital_resource_manager_agent":
            score -= 18
        if has_resource_constraints and "resource" in agent.role:
            score -= 10
        relevance = " ".join(str(value).lower() for value in priority_metadata.get("specialty_relevance", {}).values())
        if any(term in relevance for term in ("primary", "high", "major")) and agent in self.registry.find_for_services(services):
            score -= 5
        return score

    def _selection_reason(
        self,
        agent: BaseAgent,
        services: list[str],
        high_severity: bool,
        theatre_need: bool,
        transfer_need: bool,
        resource_context_available: bool,
        has_resource_constraints: bool,
    ) -> str:
        reasons: list[str] = []
        if agent.agent_id in self.CORE_EARLY_AGENT_IDS or agent.agent_id in self.CORE_LATE_AGENT_IDS:
            reasons.append("core coordination/safety governance role")
        if agent in self.registry.find_for_services(services):
            reasons.append("matches Step 1 identified services")
        if high_severity and agent.agent_id in self.HIGH_SEVERITY_AGENT_IDS:
            reasons.append("high severity or ICU/HDU trigger")
        if theatre_need and agent.agent_id in self.THEATRE_AGENT_IDS:
            reasons.append("operative/theatre trigger")
        if transfer_need and agent.agent_id in self.TRANSFER_AGENT_IDS:
            reasons.append("transfer or bed-management trigger")
        if resource_context_available and agent.agent_id == "hospital_resource_manager_agent":
            reasons.append("resource_context provided")
        if has_resource_constraints and "resource" in agent.role:
            reasons.append("resource constraint signal")
        if agent.agent_id == "patient_voice_agent":
            reasons.append("patient-centred MDT check")
        return "; ".join(reasons) if reasons else "selected by orchestrator fallback"

    def generate_opinion(
        self,
        patient_context: JsonDict,
        resource_context: JsonDict | None = None,
        context: JsonDict | None = None,
    ) -> ClinicalOpinion:
        """Return a descriptive orchestrator opinion for direct A2A calls."""

        return ClinicalOpinion(
            agent_id=self.agent_id,
            department=self.department,
            clinical_summary="Orchestrator is responsible for discovery/calling and does not produce final pathway alone.",
            recommendations=["Call call_relevant_agents(...) for Step_2_Call_Relevant_Agents."],
            contraindications_or_warnings=["Do not use orchestrator output alone as a final clinical pathway."],
            required_diagnostics=[],
            required_treatments=[],
            required_monitoring=["Track selected agents, messages, artifacts, safety flags, and conflicts."],
            resource_requests=[],
            estimated_timeline=["Step 2 should run after Step 1 service identification."],
            escalation_criteria=list(self.escalation_triggers),
            discharge_considerations=[],
            confidence=0.7,
            assumptions=["This direct opinion is informational; Step 2 output requires call_relevant_agents."],
            safety_flags=[],
        )

    def _select_agents(
        self,
        services: list[str],
        high_severity: bool,
        theatre_need: bool,
        transfer_need: bool,
        resource_context_available: bool,
        has_resource_constraints: bool,
    ) -> OrderedDict[str, BaseAgent]:
        selected: OrderedDict[str, BaseAgent] = OrderedDict()

        def add(agent_id: str) -> None:
            agent = self.registry.get(agent_id)
            if agent is not None:
                selected.setdefault(agent.agent_id, agent)

        for agent_id in self.CORE_EARLY_AGENT_IDS:
            add(agent_id)

        for agent in self.registry.find_for_services(services):
            if agent.agent_id not in {self.agent_id, "safety_critic_agent", "conflict_checker_agent", "feasibility_checker_agent"}:
                selected.setdefault(agent.agent_id, agent)

        add("patient_voice_agent")
        if resource_context_available:
            add("hospital_resource_manager_agent")
        if high_severity:
            for agent_id in self.HIGH_SEVERITY_AGENT_IDS:
                add(agent_id)
        if theatre_need:
            for agent_id in self.THEATRE_AGENT_IDS:
                add(agent_id)
        if transfer_need or has_resource_constraints:
            for agent_id in self.TRANSFER_AGENT_IDS:
                add(agent_id)

        for agent_id in self.CORE_LATE_AGENT_IDS:
            add(agent_id)

        return selected

    @staticmethod
    def _detect_transfer_need(patient_context: JsonDict, services: list[str]) -> bool:
        text = normalise_token(str(patient_context)) + " " + " ".join(normalise_token(service) for service in services)
        return any(term in text for term in ["transfer", "inter site", "regional", "tertiary", "specialist centre"])

    @staticmethod
    def _has_resource_constraints(resource_context: Any | None) -> bool:
        normalised = ResourceStateAdapter.normalize(resource_context)
        if normalised is None:
            return False
        return any(state.constraints for state in normalised.departments.values())

    @staticmethod
    def _collect_safety_flags(artifacts: list[JsonDict]) -> list[str]:
        flags: list[str] = []
        for artifact in artifacts:
            content = artifact.get("content", {})
            flags.extend(str(item) for item in content.get("safety_flags", []) if item)
            flags.extend(str(item) for item in artifact.get("risks", []) if item and "Draft output only" not in str(item))
        return _dedupe(flags)

    @staticmethod
    def _collect_unresolved_conflicts(artifacts: list[JsonDict]) -> list[str]:
        conflicts: list[str] = []
        for artifact in artifacts:
            content = artifact.get("content", {})
            metadata = content.get("metadata", {})
            conflicts.extend(str(item) for item in metadata.get("unresolved_conflicts", []) if item)
        return _dedupe(conflicts)

    @staticmethod
    def _collect_assumptions(artifacts: list[JsonDict]) -> list[str]:
        assumptions: list[str] = []
        for artifact in artifacts:
            assumptions.extend(str(item) for item in artifact.get("assumptions", []) if item)
        return _dedupe(assumptions)


def Step_2_Call_Relevant_Agents(
    diagnosed_patient_input: JsonDict,
    identified_services: list[Any] | tuple[Any, ...] | None,
    resource_state_input: Any | None = None,
    registry: AgentRegistry | None = None,
) -> Step2AgentCallResult:
    """Convenience function for the Step 2 agent selection/calling workflow."""

    orchestrator = OrchestratorAgent(registry=registry)
    return orchestrator.call_relevant_agents(
        patient_context=diagnosed_patient_input,
        identified_services=identified_services,
        resource_context=resource_state_input,
    )


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value and value not in seen:
            seen.add(value)
            result.append(value)
    return result
