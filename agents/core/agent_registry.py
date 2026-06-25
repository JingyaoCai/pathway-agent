"""Agent registry and discovery utilities."""

from __future__ import annotations

from collections import OrderedDict
from typing import Iterable

from .base_agent import BaseAgent


def normalise_token(value: str) -> str:
    """Normalise service/capability strings for registry matching."""

    return (
        value.lower()
        .replace("&", "and")
        .replace("/", " ")
        .replace("-", " ")
        .replace("_", " ")
        .strip()
    )


def service_expansions(service: str) -> list[str]:
    """Expand common UK hospital service terms into registry aliases."""

    value = normalise_token(service)
    expansions = {
        "aande": ["emergency", "ed", "emergency medicine"],
        "a e": ["emergency", "ed", "emergency medicine"],
        "ae": ["emergency", "ed", "emergency medicine"],
        "ed": ["emergency", "emergency medicine"],
        "amu": ["acute medicine", "amu", "medical take"],
        "sdec": ["acute medicine", "sdec"],
        "surgery": ["general surgery", "theatre", "anaesthetics"],
        "general surgical": ["general surgery", "theatre", "anaesthetics"],
        "appendicitis": ["general surgery", "radiology", "laboratory", "pharmacy", "theatre", "anaesthetics"],
        "icu": ["critical care", "icu", "bed management"],
        "hdu": ["critical care", "hdu", "bed management"],
        "critical care": ["critical care", "icu", "hdu", "bed management"],
        "imaging": ["radiology"],
        "ct": ["radiology", "ct"],
        "mri": ["radiology", "mri"],
        "bloods": ["laboratory"],
        "labs": ["laboratory"],
        "antibiotics": ["microbiology", "pharmacy", "antibiotic stewardship"],
        "antimicrobial": ["microbiology", "pharmacy", "antibiotic stewardship"],
        "discharge": ["discharge planning", "pharmacy", "community care"],
        "frailty": ["geriatrics", "physiotherapy", "occupational therapy", "discharge planning"],
    }
    result = [value]
    result.extend(expansions.get(value, []))
    return list(OrderedDict.fromkeys(result))


class AgentRegistry:
    """Registry for discovering agents by id, capability, or service alias."""

    def __init__(self, agents: Iterable[BaseAgent] | None = None) -> None:
        self._agents: OrderedDict[str, BaseAgent] = OrderedDict()
        if agents:
            for agent in agents:
                self.register(agent)

    def register(self, agent: BaseAgent) -> None:
        """Register or replace an agent instance by agent_id."""

        if agent.agent_id in self._agents:
            raise ValueError(f"Duplicate agent_id registered: {agent.agent_id}")
        self._agents[agent.agent_id] = agent

    def get(self, agent_id: str) -> BaseAgent | None:
        """Return an agent by id."""

        return self._agents.get(agent_id)

    def all_agents(self) -> list[BaseAgent]:
        """Return all registered agents in registration order."""

        return list(self._agents.values())

    def all_agent_cards(self) -> list[dict]:
        """Return all registered agent cards as dictionaries."""

        return [agent.get_agent_card().to_dict() for agent in self._agents.values()]

    def find_by_capability(self, capability: str) -> list[BaseAgent]:
        """Find agents whose AgentCard declares a matching capability."""

        needle = normalise_token(capability)
        return [
            agent
            for agent in self._agents.values()
            if self._matches_agent(agent, needle, strict_capability=True)
        ]

    def find_for_service(self, service: str) -> list[BaseAgent]:
        """Find agents relevant to a Step 1 identified service."""

        needles = service_expansions(service)
        matches: list[BaseAgent] = []
        for agent in self._agents.values():
            if any(self._matches_agent(agent, needle) for needle in needles):
                matches.append(agent)
        return matches

    def find_for_services(self, services: Iterable[str]) -> list[BaseAgent]:
        """Find unique agents relevant to multiple services."""

        found: OrderedDict[str, BaseAgent] = OrderedDict()
        for service in services:
            for agent in self.find_for_service(service):
                found.setdefault(agent.agent_id, agent)
        return list(found.values())

    @staticmethod
    def _matches_agent(agent: BaseAgent, needle: str, strict_capability: bool = False) -> bool:
        card = agent.get_agent_card()
        capability_texts = [normalise_token(item) for item in card.capabilities]
        if needle in capability_texts:
            return True
        if strict_capability:
            return any(needle in capability or capability in needle for capability in capability_texts)

        haystack = " ".join(
            [
                normalise_token(card.name),
                normalise_token(card.department),
                normalise_token(card.role),
                *capability_texts,
                *[normalise_token(item) for item in getattr(agent, "service_aliases", [])],
            ]
        )
        return needle in haystack or haystack in needle


def build_default_agent_registry() -> AgentRegistry:
    """Build the default Step 2 registry with core, department, and cross-cutting agents."""

    from agents.cross_cutting import (
        ConflictCheckerAgent,
        FeasibilityCheckerAgent,
        HospitalResourceManagerAgent,
        PatientVoiceAgent,
        SafetyCriticAgent,
    )
    from agents.departments import build_department_agents

    from .mdt_coordinator_agent import MDTCoordinatorAgent
    from .patient_summary_agent import PatientSummaryAgent
    from .timeline_generator_agent import TimelineGeneratorAgent

    agents: list[BaseAgent] = [
        PatientSummaryAgent(),
        MDTCoordinatorAgent(),
        TimelineGeneratorAgent(),
        *build_department_agents(),
        HospitalResourceManagerAgent(),
        PatientVoiceAgent(),
        SafetyCriticAgent(),
        ConflictCheckerAgent(),
        FeasibilityCheckerAgent(),
    ]
    return AgentRegistry(agents)
