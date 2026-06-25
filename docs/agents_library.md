# Agents Library Design

## Structure

```text
agents/
  core/
    a2a_protocol.py
    agent_card.py
    agent_registry.py
    base_agent.py
    orchestrator_agent.py
    mdt_coordinator_agent.py
    patient_summary_agent.py
    timeline_generator_agent.py
    resource_models.py
  departments/
    catalog.py
    emergency_medicine/
    acute_medicine/
    cardiology/
    respiratory/
    neurology/
    gastroenterology/
    nephrology_or_renal/
    oncology/
    haematology/
    infectious_disease/
    endocrinology_diabetes/
    geriatrics/
    orthopaedics/
    general_surgery/
    urology/
    vascular_surgery/
    anaesthetics_theatre/
    critical_care/
    ward_care/
    radiology/
    laboratory/
    pathology/
    microbiology/
    pharmacy/
    nursing/
    rehabilitation/
    dietetics/
    discharge_planning/
    palliative_care/
  cross_cutting/
    resource_manager_agent.py
    patient_voice_agent.py
    safety_critic_agent.py
    conflict_checker_agent.py
    feasibility_checker_agent.py
```

The registry currently includes 86 callable agents: core coordination, department clinical/resource agents, and cross-cutting safety/resource/governance agents. `OrchestratorAgent` is the caller and is exported but not registered as a normal callee.

## Protocol Objects

`AgentCard` is the discovery contract. The registry searches card capabilities, service aliases, names, roles, and departments.

`A2ATask` is the work item. For Step 2 it carries:

- `patient_context`: current `DiagnosedPatientInput`
- `resource_context`: optional resource state
- `requested_capabilities`: Step 1 services
- `priority`: routine or urgent

`A2AMessage` records request/response flow. The orchestrator sends `task.request` and records `artifact.response`.

`A2AArtifact` is immutable task output. Its `content` is the standard `ClinicalOpinion` dictionary.

`ClinicalOpinion` is used for both clinical and resource opinions. Resource agents populate resource fields and use `artifact_type="resource_opinion"`.

## Adding a Department Agent

Most department agents should be added in `agents/departments/catalog.py` as an `AgentSpec` through `_clinical(...)`.

Minimum information:

- class name
- human-readable name
- department
- service aliases
- focus areas
- default diagnostics
- default treatments
- monitoring
- resource dependencies
- escalation triggers
- related departments

Then export the class from the relevant department package `__init__.py`.

Use a custom class only when behaviour cannot be represented by the generic `ClinicalDepartmentAgent`. A custom class should still inherit `BaseAgent` or `ClinicalDepartmentAgent` and return `ClinicalOpinion`.

## Adding a Resource Agent

Add a `_resource(...)` spec in `agents/departments/catalog.py`.

Resource agents should cover:

- current or assumed capacity
- required resource type
- estimated waiting time
- bottleneck or constraint
- feasible alternatives
- escalation option
- pathway timeline impact
- lower confidence when live resource data is missing

The generic `ResourceDepartmentAgent` already implements this fallback and uses `ResourceStateAdapter.get_department_state(...)`.

## Connecting Future ResourceStateInput

The placeholder models are in `agents/core/resource_models.py`:

- `ResourceStateInput`
- `DepartmentResourceState`
- `ResourceAvailability`
- `ResourceConstraint`
- `WaitingTime`

Future hospital feeds can either instantiate these dataclasses directly or pass a dictionary to `ResourceStateAdapter.normalize(...)`.

Supported dictionary shape is intentionally flexible:

```python
resource_context = {
    "hospital_site": "Mock NHS General",
    "departments": {
        "General Surgery": {
            "availability": [
                {"resource_type": "SAU bed", "available": True, "quantity": 2, "unit": "beds"}
            ],
            "constraints": [
                {"resource_type": "theatre", "severity": "moderate", "description": "Emergency list delayed"}
            ],
            "waiting_times": [
                {"resource_type": "emergency theatre", "estimated_wait": "2", "unit": "hours"}
            ],
        }
    },
}
```

When `resource_context` is `None`, each resource agent returns an assumption-based response with lower confidence and explicit safety flags.

## Example Flow

```python
import json
from agents import Step_2_Call_Relevant_Agents

with open("data/clinical_data/clinical_data1.json", encoding="utf-8") as handle:
    patient = json.load(handle)

result = Step_2_Call_Relevant_Agents(
    diagnosed_patient_input=patient,
    identified_services=["general surgery", "radiology", "laboratory", "pharmacy"],
    resource_state_input=None,
)

payload = result.to_dict()
print([agent["agent_id"] for agent in payload["selected_agents"]])
print(payload["safety_flags"])
print(payload["next_step_payload_for_mdt_discussion_loop"]["mdt_agenda"])
```

The output is a `Step2AgentCallResult` containing selected agents, skipped agents with reasons, A2A messages, artifacts, clinical opinions, resource opinions, safety flags, unresolved conflicts, assumptions, and the payload for the MDT discussion loop.

Selected agent cards include `selection_priority_score` and `selection_reason`. The orchestrator derives these from Step 1 service matches, severity/clinical priority metadata, specialty relevance, resource-constraint signals, resource context availability, high-acuity triggers, theatre triggers, and transfer/bed-management triggers.

## Safety Boundaries

This library is a pathway simulation and clinical decision-support prototype. Code-level safeguards include:

- all `ClinicalOpinion` outputs use `validation_status="draft_requires_clinician_validation"`
- individual specialty agents cannot produce the final pathway
- `SafetyCriticAgent` is always called in Step 2
- resource agents lower confidence when live resource data is missing
- high-acuity and operative cases trigger critical care, theatre, anaesthetics, and bed-management review
- final TreatmentPlan, CarePlan, ResourceManagementPlan, and TimeSpecificPathwaySchedule remain downstream orchestration outputs
