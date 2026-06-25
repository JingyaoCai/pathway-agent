# MDT_Pathway_Generation

Prototype library for generating patient in-hospital pathways from diagnosed patient data and hospital resource state.

The current implementation focuses on `Step_2_Call_Relevant_Agents`: an A2A-style hospital MDT agent library that discovers relevant clinical, resource, safety, and coordination agents, calls them through structured task/message/artifact objects, and returns a serialisable `Step2AgentCallResult`.

## Quick Start

Run the tests with the standard library:

```bash
python3 -m unittest discover -s tests -v
```

Call Step 2 from Python:

```python
import json
from agents import Step_2_Call_Relevant_Agents

with open("data/clinical_data/clinical_data1.json", encoding="utf-8") as handle:
    patient = json.load(handle)

result = Step_2_Call_Relevant_Agents(
    diagnosed_patient_input=patient,
    identified_services=["general surgery", "radiology", "pharmacy"],
    resource_state_input=None,
)

print(result.to_dict()["selected_agents"])
```

## Agent Library

Core modules:

- `agents/core/a2a_protocol.py`: `AgentCard`, `A2AMessage`, `A2ATask`, `A2AArtifact`, `ClinicalOpinion`, `Step2AgentCallResult`.
- `agents/core/base_agent.py`: provider-agnostic `BaseAgent`, `ClinicalDepartmentAgent`, and `ResourceDepartmentAgent`.
- `agents/core/agent_registry.py`: registration and capability/service discovery.
- `agents/core/orchestrator_agent.py`: Step 2 selection, prioritisation, A2A calls, and result aggregation.
- `agents/core/resource_models.py`: placeholder `ResourceStateInput` and normalisation adapter.

Department agents live under `agents/departments/`. The concrete classes are metadata-driven in `agents/departments/catalog.py` and exported through department packages such as `agents.departments.cardiology`.

Cross-cutting agents live under `agents/cross_cutting/`:

- `HospitalResourceManagerAgent`
- `PatientVoiceAgent`
- `SafetyCriticAgent`
- `ConflictCheckerAgent`
- `FeasibilityCheckerAgent`

## A2A-Style Communication

Every agent exposes an `AgentCard` with id, role, department, capabilities, input/output schemas, supported message types, safety constraints, resource dependencies, and escalation triggers.

The orchestrator creates an `A2ATask`, sends `A2AMessage` requests to selected agents, receives `A2AArtifact` responses, and stores each artifact's `ClinicalOpinion` content. Agents do not share internal state; context moves through task payloads, messages, and artifacts.

All outputs are structured dataclasses with `.to_dict()` and are JSON serialisable.

## Step 2 Selection Rules

`OrchestratorAgent.call_relevant_agents(...)`:

- reads Step 1 `identified_services`
- discovers relevant clinical and resource agents from `AgentRegistry`
- uses Step 1 `SeverityLevel`, `ClinicalPriority`, `SpecialtyRelevance`, and `ResourceConstraint` fields when supplied
- always calls core coordination agents and `SafetyCriticAgent`
- calls `HospitalResourceManagerAgent` when `resource_state_input` exists
- adds critical care, ICU/HDU, nursing, and bed management agents for high-acuity cases
- adds anaesthetics, theatre, perioperative, and bed agents for operative/theatre cases
- returns `Step2AgentCallResult` with selected/skipped agents, selection priority metadata, messages, artifacts, opinions, safety flags, conflicts, assumptions, and MDT-loop payload

## ResourceStateInput

`ResourceStateInput` is a placeholder for future live hospital resource feeds. The adapter accepts `None`, dictionaries, model instances with `to_dict()`, and partially structured future data.

When no resource data is available, resource agents return low-confidence assumption-based opinions. When data is present, the adapter extracts department availability, constraints, and waiting times from flexible keys such as `departments`, `resources`, `availability`, `constraints`, and `waiting_times`.

See [docs/agents_library.md](docs/agents_library.md) for extension details and examples.
