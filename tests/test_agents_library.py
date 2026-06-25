"""Tests for the MDT A2A-style agent library."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from agents import Step_2_Call_Relevant_Agents, build_default_agent_registry
from agents.core.a2a_protocol import A2ATask
from agents.departments.catalog import DEPARTMENT_AGENT_CLASSES
from agents.departments.cardiology import CardiologistAgent, CardiologyResourceAgent


ROOT = Path(__file__).resolve().parents[1]


def load_sample_patient() -> dict:
    with (ROOT / "data" / "clinical_data" / "clinical_data1.json").open("r", encoding="utf-8") as handle:
        return json.load(handle)


class AgentLibraryTests(unittest.TestCase):
    def test_agent_card_creation_and_serialisation(self) -> None:
        card = CardiologistAgent().get_agent_card().to_dict()
        self.assertEqual(card["agent_id"], "cardiologist_agent")
        self.assertIn("capabilities", card)
        json.dumps(card)

    def test_registry_registration_and_capability_discovery(self) -> None:
        registry = build_default_agent_registry()
        cardiology_agents = registry.find_by_capability("cardiology")
        self.assertTrue(any(agent.agent_id == "cardiologist_agent" for agent in cardiology_agents))
        self.assertIsNotNone(registry.get("safety_critic_agent"))

    def test_major_department_clinical_agents_handle_basic_task(self) -> None:
        patient = load_sample_patient()
        task = A2ATask(
            task_type="step2_agent_call",
            patient_context=patient,
            requested_capabilities=["mdt_input"],
        )
        clinical_classes = [
            agent_class
            for agent_class in DEPARTMENT_AGENT_CLASSES.values()
            if getattr(agent_class, "role", "") == "clinical_specialist"
        ]
        self.assertGreaterEqual(len(clinical_classes), 30)
        for agent_class in clinical_classes:
            with self.subTest(agent=agent_class.__name__):
                artifact = agent_class().handle_task(task).to_dict()
                self.assertEqual(artifact["content"]["agent_id"], agent_class.agent_id)
                self.assertIn("requires_clinician_validation", artifact["content"]["validation_status"])
                json.dumps(artifact)

    def test_resource_agent_handles_missing_resource_context(self) -> None:
        patient = load_sample_patient()
        task = A2ATask(
            task_type="step2_agent_call",
            patient_context=patient,
            resource_context=None,
            requested_capabilities=["cardiology"],
        )
        artifact = CardiologyResourceAgent().handle_task(task).to_dict()
        self.assertEqual(artifact["artifact_type"], "resource_opinion")
        self.assertLess(artifact["confidence"], 0.5)
        self.assertTrue(any("missing" in item.lower() for item in artifact["assumptions"]))

    def test_step2_selects_relevant_agents_and_safety_critic(self) -> None:
        patient = load_sample_patient()
        result = Step_2_Call_Relevant_Agents(
            patient,
            ["general surgery", "radiology", "laboratory", "pharmacy"],
        ).to_dict()
        selected_ids = {agent["agent_id"] for agent in result["selected_agents"]}
        self.assertIn("general_surgeon_agent", selected_ids)
        self.assertIn("general_surgery_resource_agent", selected_ids)
        self.assertIn("radiologist_agent", selected_ids)
        self.assertIn("pharmacist_agent", selected_ids)
        self.assertIn("safety_critic_agent", selected_ids)
        json.dumps(result)

    def test_resource_context_triggers_hospital_resource_manager(self) -> None:
        patient = load_sample_patient()
        resource_context = {
            "hospital_site": "Mock NHS General",
            "departments": {
                "General Surgery": {
                    "availability": [{"resource_type": "SAU bed", "available": True, "quantity": 2, "unit": "beds"}],
                    "waiting_times": [{"resource_type": "emergency theatre", "estimated_wait": "2", "unit": "hours"}],
                }
            },
        }
        result = Step_2_Call_Relevant_Agents(patient, ["general surgery"], resource_context).to_dict()
        selected_ids = {agent["agent_id"] for agent in result["selected_agents"]}
        self.assertIn("hospital_resource_manager_agent", selected_ids)
        self.assertTrue(any(opinion["agent_id"] == "hospital_resource_manager_agent" for opinion in result["resource_opinions"]))

    def test_high_severity_triggers_critical_care_and_bed_agents(self) -> None:
        patient = load_sample_patient()
        patient = json.loads(json.dumps(patient))
        patient["clinical_information_input"]["preliminary_diagnosis"].append("Sepsis with hypotension and rising lactate; possible ICU need.")
        result = Step_2_Call_Relevant_Agents(patient, ["acute medicine", "critical care"]).to_dict()
        selected_ids = {agent["agent_id"] for agent in result["selected_agents"]}
        self.assertIn("critical_care_consultant_agent", selected_ids)
        self.assertIn("i_c_u_doctor_agent", selected_ids)
        self.assertIn("bed_manager_agent", selected_ids)
        self.assertIn("safety_critic_agent", selected_ids)

    def test_theatre_scenario_triggers_anaesthetics_and_theatre(self) -> None:
        patient = load_sample_patient()
        result = Step_2_Call_Relevant_Agents(patient, ["general surgery", "theatre"]).to_dict()
        selected_ids = {agent["agent_id"] for agent in result["selected_agents"]}
        self.assertIn("anaesthetist_agent", selected_ids)
        self.assertIn("theatre_coordinator_agent", selected_ids)
        self.assertIn("theatre_resource_agent", selected_ids)

    def test_mock_patient_completes_end_to_end_step2(self) -> None:
        patient = {
            "case_id": "mock-case",
            "clinical_information_input": {
                "patient_information": {"age": "72 years", "sex": "Female"},
                "chief_complaint": "Shortness of breath and fever.",
                "preliminary_diagnosis": ["Community acquired pneumonia with oxygen requirement."],
                "management_plan": ["Antibiotics, oxygen, chest X-ray, blood tests."],
            },
        }
        result = Step_2_Call_Relevant_Agents(patient, ["respiratory", "microbiology", "pharmacy"]).to_dict()
        self.assertEqual(result["next_step_payload_for_mdt_discussion_loop"]["task_id"], result["task_id"])
        self.assertTrue(result["clinical_opinions"])
        self.assertTrue(result["resource_opinions"])
        json.dumps(result)


if __name__ == "__main__":
    unittest.main()
