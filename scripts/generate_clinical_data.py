#!/usr/bin/env python3
"""Generate clinical_data JSON files from 100_admission_notes.xlsx.

This script intentionally uses only the Python standard library so it can run
in this small project without installing Excel parsing dependencies.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET


SPREADSHEET_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS = {"a": SPREADSHEET_NS}
REQUIRED_COLUMNS = (
    "clinical_note_id",
    "note_subject",
    "note_type",
    "clean_note_text",
)


MOJIBAKE_REPLACEMENTS = {
    "â€“": "–",
    "â€”": "—",
    "â€˜": "‘",
    "â€™": "’",
    "â€œ": "“",
    "â€\x9d": "”",
    "â€¢": "•",
    "â†‘": "↑",
    "â†“": "↓",
    "â‰¥": "≥",
    "â™‚": "♂",
    "Âµ": "µ",
    "Â²": "²",
    "Â°": "°",
    "Â±": "±",
    "Â": "",
}

TYPO_REPLACEMENTS = {
    r"\bDedm\b": "Derm",
    r"\bwotrk\b": "work",
    r"\bcommuniity\b": "community",
    r"\bot provided\b": "not provided",
    r"\bfumnction\b": "function",
    r"\blyin g\b": "lying",
    r"\bprogre ssively\b": "progressively",
    r"\bbreathin g\b": "breathing",
    r"\bonwalking\b": "on walking",
    r"\bon exertionthen\b": "on exertion then",
    r"\bfrommm\b": "from",
    r"\bknoewn\b": "known",
    r"\bva ping\b": "vaping",
    r"\buistory\b": "history",
    r"\bconstatn\b": "constant",
    r"\bconstpiation\b": "constipation",
    r"\bbleding\b": "bleeding",
    r"\bufrgency\b": "urgency",
    r"\bnomelaena\b": "no melaena",
    r"\bposibility\b": "possibility",
    r"\breguular\b": "regular",
    r"\bofice\b": "office",
    r"\bprematuee\b": "premature",
    r"\bdjischarge\b": "discharge",
    r"\bpa raesthesia\b": "paraesthesia",
    r"\bwel\b": "well",
    r"\bhurs\b": "hours",
    r"\beven ing\b": "evening",
    r"\bwifthout\b": "without",
    r"\bpolyfdipsia\b": "polydipsia",
    r"\bdysurja\b": "dysuria",
    r"\bseverall\b": "several",
    r"\bNlo\b": "No",
    r"\bcurrejt\b": "current",
    r"\breportesd\b": "reported",
    r"\bchildhod\b": "childhood",
    r"\bonly passing\b": "only passing",
    r"\bof dysuria\b": "of dysuria",
    r"\bofdysuria\b": "of dysuria",
    r"\bNoo\b": "No",
    r"\bwheze\b": "wheeze",
    r"\brpolonged\b": "prolonged",
    r"\bconnsolidation\b": "consolidation",
    r"\bbeyon d\b": "beyond",
    r"\bhby\b": "by",
    r"\bsuport\b": "support",
    r"\bfmaily\b": "family",
    r"\bmote\b": "more",
    r"\bNeur o\b": "Neuro",
    r"\bAhem\b": "Haem",
    r"\bm ovement\b": "movement",
    r"\brequire s\b": "requires",
    r"\br enal\b": "renal",
    r"\bo r\b": "or",
    r"\bi n\b": "in",
    r"\bw ith\b": "with",
    r"\bfo r\b": "for",
    r"\bh ours\b": "hours",
    r"\breporte d\b": "reported",
}

ABBREVIATION_REPLACEMENTS = {
    r"\bSOB\b": "shortness of breath",
    r"\bCP\b": "chest pain",
    r"\babx\b": "antibiotics",
    r"\bABx\b": "antibiotics",
    r"\bAbx\b": "antibiotics",
    r"\babdo\b": "abdominal",
    r"\bAbdo\b": "Abdominal",
    r"\bHx\b": "History",
    r"\bhx\b": "history",
    r"\bSx\b": "symptoms",
    r"\bsx\b": "symptoms",
}

SECTION_HEADINGS = {
    "clerking doctor": "clerking_doctor",
    "clerking dr": "clerking_doctor",
    "patient information": "patient_information",
    "presenting complaint": "presenting_complaint",
    "history of presenting complaint": "history_of_present_illness",
    "history of present illness": "history_of_present_illness",
    "hpc": "history_of_present_illness",
    "hopc": "history_of_present_illness",
    "review of systems": "review_of_systems",
    "past medical history": "past_medical_history",
    "past medical hx": "past_medical_history",
    "pmh": "past_medical_history",
    "medications": "medication_history",
    "medication history": "medication_history",
    "regular medications": "medication_history",
    "allergies": "allergy_history",
    "allergy history": "allergy_history",
    "social history": "social_history",
    "family history": "family_history",
    "on examination": "physical_examination",
    "examination": "physical_examination",
    "physical examination": "physical_examination",
    "observations": "vital_signs",
    "obs": "vital_signs",
    "vital signs": "vital_signs",
    "investigations": "auxiliary_investigations",
    "auxiliary investigations": "auxiliary_investigations",
    "impression": "preliminary_diagnosis",
    "preliminary diagnosis": "preliminary_diagnosis",
    "diagnosis": "preliminary_diagnosis",
    "assessment": "preliminary_diagnosis",
    "plan": "management_plan",
    "management plan": "management_plan",
}


def shared_string_text(si: ET.Element) -> str:
    return "".join(
        text_node.text or ""
        for text_node in si.iter(f"{{{SPREADSHEET_NS}}}t")
    )


def column_index(cell_reference: str) -> int:
    column_letters = "".join(ch for ch in cell_reference if ch.isalpha())
    if not column_letters:
        raise ValueError(f"Cell reference has no column letters: {cell_reference!r}")

    index = 0
    for letter in column_letters:
        index = index * 26 + (ord(letter.upper()) - ord("A") + 1)
    return index - 1


def read_xlsx_rows(path: Path) -> list[dict[str, str]]:
    with zipfile.ZipFile(path) as workbook:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in workbook.namelist():
            shared_root = ET.fromstring(workbook.read("xl/sharedStrings.xml"))
            shared_strings = [
                shared_string_text(si)
                for si in shared_root.findall("a:si", NS)
            ]

        sheet_root = ET.fromstring(workbook.read("xl/worksheets/sheet1.xml"))
        raw_rows: list[list[str]] = []

        for row_node in sheet_root.findall(".//a:sheetData/a:row", NS):
            values_by_index: dict[int, str] = {}
            for cell_node in row_node.findall("a:c", NS):
                cell_type = cell_node.attrib.get("t")
                cell_ref = cell_node.attrib.get("r", "")
                value_node = cell_node.find("a:v", NS)
                cell_value = ""

                if cell_type == "s" and value_node is not None:
                    cell_value = shared_strings[int(value_node.text or "0")]
                elif cell_type == "inlineStr":
                    cell_value = "".join(
                        text_node.text or ""
                        for text_node in cell_node.iter(f"{{{SPREADSHEET_NS}}}t")
                    )
                elif value_node is not None:
                    cell_value = value_node.text or ""

                values_by_index[column_index(cell_ref)] = cell_value

            if values_by_index:
                raw_rows.append([
                    values_by_index.get(index, "")
                    for index in range(max(values_by_index) + 1)
                ])

    if not raw_rows:
        raise ValueError(f"No rows found in {path}")

    headers = [header.strip() for header in raw_rows[0]]
    missing = [name for name in REQUIRED_COLUMNS if name not in headers]
    if missing:
        raise ValueError(f"Missing required Excel column(s): {', '.join(missing)}")

    rows: list[dict[str, str]] = []
    for excel_row_number, raw_row in enumerate(raw_rows[1:], start=2):
        row: dict[str, str] = {"_excel_row_number": str(excel_row_number)}
        for column_index_, header in enumerate(headers):
            row[header] = raw_row[column_index_] if column_index_ < len(raw_row) else ""
        rows.append(row)

    return rows


def normalize_mojibake(text: str) -> str:
    for bad, good in MOJIBAKE_REPLACEMENTS.items():
        text = text.replace(bad, good)
    return text


def clean_note_text(text: str) -> str:
    text = normalize_mojibake(text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    text = text.replace("\u00a0", " ")

    for pattern, replacement in TYPO_REPLACEMENTS.items():
        text = re.sub(pattern, replacement, text)
    for pattern, replacement in ABBREVIATION_REPLACEMENTS.items():
        text = re.sub(pattern, replacement, text)

    cleaned_lines = []
    for line in text.split("\n"):
        line = re.sub(r" {2,}", " ", line.strip())
        line = re.sub(r"\s+([,.;:])", r"\1", line)
        cleaned_lines.append(line)

    text = "\n".join(cleaned_lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def blank_like_template(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: blank_like_template(child) for key, child in value.items()}
    if isinstance(value, list):
        return []
    if isinstance(value, str):
        return "Not stated"
    return None


def normalise_heading(line: str) -> str:
    line = line.strip().strip(":")
    line = re.sub(r"^\W+|\W+$", "", line)
    line = re.sub(r"\s+", " ", line)
    return line.lower()


def split_sections(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {"unsectioned": []}
    current = "unsectioned"

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue

        heading = normalise_heading(stripped)
        if heading in SECTION_HEADINGS:
            current = SECTION_HEADINGS[heading]
            sections.setdefault(current, [])
            continue

        sections.setdefault(current, []).append(stripped)

    return sections


def clean_item(line: str) -> str:
    return re.sub(r"^\s*[-•]\s*", "", line).strip()


def meaningful_lines(lines: list[str]) -> list[str]:
    return [clean_item(line) for line in lines if clean_item(line)]


def first_sentence_or_line(lines: list[str]) -> str:
    if not lines:
        return "Not stated"
    first = clean_item(lines[0])
    match = re.match(r"(.+?[.!?])(?:\s|$)", first)
    return match.group(1).strip() if match else first


def join_lines(lines: list[str], default: str = "Not stated") -> str:
    items = meaningful_lines(lines)
    return " ".join(items) if items else default


def parse_labeled_lines(lines: list[str]) -> tuple[dict[str, str], list[str]]:
    labels: dict[str, str] = {}
    unlabeled: list[str] = []
    current_label: str | None = None

    for raw_line in meaningful_lines(lines):
        match = re.match(r"^([A-Za-z][A-Za-z /&+-]{0,40}):\s*-?\s*(.*)$", raw_line)
        if match:
            current_label = normalise_heading(match.group(1))
            labels[current_label] = match.group(2).strip()
            continue

        if current_label and current_label in labels:
            labels[current_label] = f"{labels[current_label]} {raw_line}".strip()
        else:
            unlabeled.append(raw_line)

    return labels, unlabeled


def split_phrases(value: str) -> list[str]:
    value = re.sub(r"^(and|with)\s+", "", value.strip(), flags=re.IGNORECASE)
    parts = [
        part.strip(" .;")
        for part in re.split(r";|,(?=\s+(?:no|No|and|with|[A-Za-z]))", value)
    ]
    return [part for part in parts if part]


def normalise_date(value: str, *, date_of_birth: bool = False) -> str:
    match = re.search(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b", value)
    if not match:
        return "Not stated"

    day, month, year = match.groups()
    year_number = int(year)
    if len(year) == 2:
        if date_of_birth:
            year_number += 1900 if year_number > 26 else 2000
        else:
            year_number += 2000
    return f"{year_number:04d}-{int(month):02d}-{int(day):02d}"


def extract_match(pattern: str, text: str, default: str = "Not stated") -> str:
    match = re.search(pattern, text, flags=re.IGNORECASE)
    return match.group(1).strip(" .,;") if match else default


def parse_doctor(lines: list[str]) -> dict[str, str]:
    doctor = {"name": "Not stated", "role": "Not stated"}
    if not lines:
        return doctor

    line = clean_item(lines[0])
    if "," in line:
        name, role = line.split(",", 1)
        doctor["name"] = name.strip()
        doctor["role"] = role.strip()
        return doctor

    paren_match = re.match(r"^(.*?)\s*\((.*?)\)\s*$", line)
    if paren_match:
        doctor["name"] = paren_match.group(1).strip()
        doctor["role"] = paren_match.group(2).strip()
        return doctor

    role_match = re.match(
        r"^(.*?\b[A-Z][a-zA-Z.'-]+)\s+"
        r"((?:FY|F)[12]|SHO|SpR|StR|CST|CT[12]|Registrar|Consultant.*|Medical SHO.*)$",
        line,
    )
    if role_match:
        doctor["name"] = role_match.group(1).strip()
        doctor["role"] = role_match.group(2).strip()
    else:
        doctor["name"] = line
    return doctor


def parse_triage_nurse(text: str) -> dict[str, str]:
    nurse = {"name": "Not stated", "role": "Not stated", "nmc_number": "Not stated"}
    nurse_match = re.search(
        r"\bNurse\s+([A-Z][A-Za-z.' -]+?)(?:\s*\(([^)]+)\))?(?:\n|$)",
        text,
    )
    if nurse_match:
        nurse["name"] = f"Nurse {nurse_match.group(1).strip()}"
        if nurse_match.group(2):
            nurse["role"] = nurse_match.group(2).strip()

    nmc_match = re.search(r"\bNMC\s*(?:number|no\.?)\s*:\s*([A-Z0-9]+)", text, re.I)
    if nmc_match:
        nurse["nmc_number"] = nmc_match.group(1).strip()
    return nurse


def parse_admission_information(patient_text: str, full_text: str) -> dict[str, str]:
    source_text = f"{patient_text}\n{full_text}"
    return {
        "admitted_under": extract_match(
            r"admitted under\s+([^.,\n]+)", source_text
        ),
        "admission_location": extract_match(
            r"(?:to|ward/bed:)\s+([^.,\n]*(?:ward|bed|bay|hdu|amu|sau|rau)[^.,\n]*)",
            source_text,
        ),
        "admission_date": normalise_date(source_text),
        "source": extract_match(
            r"(?:via|from|following|handed over from)\s+([^.,\n]+)", source_text
        ),
    }


def parse_patient_information(lines: list[str], social_lines: list[str]) -> dict[str, str]:
    text = join_lines(lines, default="")
    social_text = join_lines(social_lines, default="")
    combined = f"{text} {social_text}"

    name = extract_match(r"\bName:\s*([^-\n,]+)", text)
    if name == "Not stated":
        name = extract_match(r"^([A-Z][A-Za-z' -]+),\s*\d{1,3}\s*[FM]\b", text)
    if name == "Not stated":
        name = extract_match(
            r"\b\d{1,3}-year-old\s+(?:woman|man|female|male)\.\s+([A-Z][A-Za-z' -]+)\.",
            text,
        )

    age = extract_match(r"\b(\d{1,3})\s*(?:-| )?(?:year|yr)s?(?:-| )?old\b", text)
    if age == "Not stated":
        age = extract_match(r"\b(\d{1,3})\s*y/o\b", text)
    if age == "Not stated":
        age = extract_match(r"\b(\d{1,3})\s*[FM]\b", text)
    if age != "Not stated" and not age.endswith("years"):
        age = f"{age} years"

    sex = "Not stated"
    if re.search(r"\b(female|woman|\d{1,3}\s*F|gender:\s*F)\b", text, re.I):
        sex = "Female"
    elif re.search(r"\b(male|man|\d{1,3}\s*M|gender:\s*M)\b", text, re.I):
        sex = "Male"

    occupation = extract_match(
        r"\b(?:works? (?:in|as)|worked as|previously worked as|prev(?:iously)? )\s+([^.;\n]+)",
        combined,
    )
    living = extract_match(r"\b(Lives? [^.;\n]+)", combined)

    return {
        "name": name,
        "sex": sex,
        "age": age,
        "date_of_birth": normalise_date(text, date_of_birth=True),
        "occupation": occupation,
        "marital_status": living,
        "ethnicity": "Not stated",
    }


def parse_hpi(
    presenting_lines: list[str],
    hpi_lines: list[str],
) -> dict[str, Any]:
    hpi = {
        "presenting_complaint": first_sentence_or_line(presenting_lines),
        "site": "Not stated",
        "onset": "Not stated",
        "character": "Not stated",
        "radiation": "Not stated",
        "associated_symptoms": [],
        "timing": "Not stated",
        "exacerbating_factors": [],
        "relieving_factors": "Not stated",
        "severity": "Not stated",
    }

    source_lines = hpi_lines if hpi_lines else presenting_lines[1:]
    labels, unlabeled = parse_labeled_lines(source_lines)
    label_map = {
        "site": "site",
        "onset": "onset",
        "character": "character",
        "radiates": "radiation",
        "radiation": "radiation",
        "associations": "associated_symptoms",
        "associated symptoms": "associated_symptoms",
        "timing": "timing",
        "exacerbating factors": "exacerbating_factors",
        "relieving factors": "relieving_factors",
        "severity": "severity",
    }

    for label, value in labels.items():
        target = label_map.get(label)
        if not target:
            continue
        if target in {"associated_symptoms", "exacerbating_factors"}:
            hpi[target] = split_phrases(value)
        else:
            hpi[target] = value or "Not stated"

    if hpi["onset"] == "Not stated":
        onset_lines = [
            line for line in unlabeled
            if re.search(r"\b(day|days|hour|hours|/7|onset|started|began|history)\b", line, re.I)
        ]
        hpi["onset"] = join_lines(onset_lines[:3])
    if hpi["timing"] == "Not stated":
        timing_lines = [
            line for line in unlabeled
            if re.search(r"\b(now|continuous|constant|worse|worsen|overnight|today|yesterday)\b", line, re.I)
        ]
        hpi["timing"] = join_lines(timing_lines[:3])
    if not hpi["associated_symptoms"]:
        symptom_lines = [
            line for line in unlabeled
            if not re.search(r"\b(recent travel|sick contact|immob|surgery|long-haul)\b", line, re.I)
        ]
        hpi["associated_symptoms"] = symptom_lines[:10]
    if not hpi["exacerbating_factors"]:
        worse_lines = [
            line for line in unlabeled
            if re.search(r"\b(worse|exertion|walking|cough|lying|movement)\b", line, re.I)
        ]
        hpi["exacerbating_factors"] = worse_lines[:5]
    if hpi["relieving_factors"] == "Not stated":
        relieving_lines = [
            line for line in unlabeled
            if re.search(r"\b(relief|relieved|eased|partial|improv)\b", line, re.I)
        ]
        hpi["relieving_factors"] = join_lines(relieving_lines[:2])
    if hpi["severity"] == "Not stated":
        severity_lines = [line for line in unlabeled if re.search(r"\b\d+/10\b", line)]
        hpi["severity"] = join_lines(severity_lines[:2])

    return hpi


def parse_review_of_systems(lines: list[str]) -> dict[str, str]:
    review = {
        "general": "Not stated",
        "cardiovascular": "Not stated",
        "respiratory": "Not stated",
        "gastrointestinal": "Not stated",
        "genitourinary": "Not stated",
        "gynaecological": "Not stated",
        "neurological": "Not stated",
        "musculoskeletal": "Not stated",
        "dermatological": "Not stated",
        "endocrine": "Not stated",
        "psychiatric": "Not stated",
    }
    labels, unlabeled = parse_labeled_lines(lines)
    aliases = {
        "general": "general",
        "systemic": "general",
        "constitutional": "general",
        "ent": "general",
        "haematological": "general",
        "cardiovascular": "cardiovascular",
        "cvs": "cardiovascular",
        "cv": "cardiovascular",
        "resp": "respiratory",
        "respiratory": "respiratory",
        "gi": "gastrointestinal",
        "gastrointestinal": "gastrointestinal",
        "gu": "genitourinary",
        "genitourinary": "genitourinary",
        "gynae": "gynaecological",
        "gynaecological": "gynaecological",
        "neuro": "neurological",
        "neurological": "neurological",
        "msk": "musculoskeletal",
        "musculoskeletal": "musculoskeletal",
        "derm": "dermatological",
        "skin": "dermatological",
        "dermatological": "dermatological",
        "endocrine": "endocrine",
        "psych": "psychiatric",
        "psychiatric": "psychiatric",
    }
    for label, value in labels.items():
        target = aliases.get(label)
        if target:
            if review[target] == "Not stated":
                review[target] = value or "Not stated"
            else:
                review[target] = f"{review[target]} {value}".strip()
    if review["general"] == "Not stated" and unlabeled:
        review["general"] = join_lines(unlabeled)
    return review


def parse_social_history(lines: list[str], patient_info: dict[str, str]) -> dict[str, str]:
    social = {
        "living_situation": "Not stated",
        "functional_status": "Not stated",
        "occupation": patient_info.get("occupation") or "Not stated",
        "smoking": "Not stated",
        "alcohol": "Not stated",
        "recreational_drugs": "Not stated",
        "travel_and_admissions": "Not stated",
    }
    for line in meaningful_lines(lines):
        lower = line.lower()
        if "live" in lower and social["living_situation"] == "Not stated":
            social["living_situation"] = line
        if any(word in lower for word in ("independent", "adl", "mobilis", "walk", "aid", "drive", "stairs")):
            social["functional_status"] = (
                line if social["functional_status"] == "Not stated"
                else f"{social['functional_status']} {line}"
            )
        if any(word in lower for word in ("work", "retired", "occupation", "job")) and social["occupation"] == "Not stated":
            social["occupation"] = line
        if "smok" in lower or "vaping" in lower:
            social["smoking"] = line
        if "alcohol" in lower or "etoh" in lower or "units" in lower:
            social["alcohol"] = line
        if "drug" in lower or "illicit" in lower or "recreational" in lower:
            social["recreational_drugs"] = line
        if any(word in lower for word in ("travel", "admission", "tb exposure", "sick contact")):
            social["travel_and_admissions"] = (
                line if social["travel_and_admissions"] == "Not stated"
                else f"{social['travel_and_admissions']} {line}"
            )
    return social


def parse_physical_examination(lines: list[str]) -> dict[str, str]:
    exam = {
        "general_appearance": "Not stated",
        "airway": "Not stated",
        "breathing": "Not stated",
        "circulation": "Not stated",
        "disability": "Not stated",
        "exposure_abdomen": "Not stated",
        "pelvic_examination": "Not stated",
    }
    labels, unlabeled = parse_labeled_lines(lines)
    aliases = {
        "gen": "general_appearance",
        "general": "general_appearance",
        "general appearance": "general_appearance",
        "a": "airway",
        "airway": "airway",
        "airway/oropharynx": "airway",
        "b": "breathing",
        "breathing": "breathing",
        "resp": "breathing",
        "respiratory": "breathing",
        "c": "circulation",
        "circulation": "circulation",
        "cvs": "circulation",
        "cv": "circulation",
        "d": "disability",
        "disability": "disability",
        "neuro": "disability",
        "neurological": "disability",
        "e": "exposure_abdomen",
        "exposure": "exposure_abdomen",
        "abd": "exposure_abdomen",
        "abdomen": "exposure_abdomen",
        "abdominal": "exposure_abdomen",
        "pelvic": "pelvic_examination",
        "pelvic examination": "pelvic_examination",
    }
    for label, value in labels.items():
        target = aliases.get(label)
        if target:
            exam[target] = value or "Not stated"
    if exam["general_appearance"] == "Not stated" and unlabeled:
        exam["general_appearance"] = join_lines(unlabeled[:2])
    return exam


def parse_vital_signs(lines: list[str]) -> dict[str, str]:
    text = "\n".join(meaningful_lines(lines))
    vitals = {
        "heart_rate": "Not stated",
        "blood_pressure": "Not stated",
        "respiratory_rate": "Not stated",
        "temperature": "Not stated",
        "oxygen_saturation": "Not stated",
    }
    patterns = {
        "heart_rate": r"\b(?:HR|heart rate)\s*:?\s*([0-9]{2,3}\s*(?:bpm|beats/min)?)",
        "blood_pressure": r"\b(?:BP|blood pressure)\s*:?\s*([0-9]{2,3}/[0-9]{2,3}\s*(?:mmHg)?)",
        "respiratory_rate": r"\b(?:RR|respiratory rate)\s*:?\s*([0-9]{1,2}\s*(?:br/min|breaths/min)?)",
        "temperature": r"\b(?:Temp|temperature)\s*:?\s*([0-9]{2}(?:\.[0-9])?\s*(?:°?C)?)",
        "oxygen_saturation": r"\b(?:SpO2|Sats?|oxygen saturation)\s*:?\s*([0-9]{2,3}%[^\n]*)",
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, text, flags=re.I)
        if match:
            vitals[key] = match.group(1).strip()
    return vitals


def lab_key(label: str) -> str:
    label = normalise_heading(label)
    label = re.sub(r"\s*\(.*?\)", "", label).strip()
    if label.startswith("fbc") or "full blood count" in label:
        return "full_blood_count"
    if label.startswith("u&e") or label.startswith("u e") or "urea" in label:
        return "urea_and_electrolytes"
    if label.startswith("crp"):
        return "crp"
    if label.startswith("vbg") or "venous blood gas" in label:
        return "venous_blood_gas"
    if label.startswith("lft"):
        return "liver_function_tests"
    aliases = {
        "fbc": "full_blood_count",
        "full blood count": "full_blood_count",
        "crp": "crp",
        "u&e": "urea_and_electrolytes",
        "u e": "urea_and_electrolytes",
        "urea and electrolytes": "urea_and_electrolytes",
        "lft": "liver_function_tests",
        "lfts": "liver_function_tests",
        "liver function tests": "liver_function_tests",
        "amylase": "amylase",
        "serum beta hcg": "serum_beta_hcg",
        "beta hcg": "serum_beta_hcg",
        "urinalysis": "urinalysis",
        "urine dip": "urinalysis",
        "vbg": "venous_blood_gas",
        "venous blood gas": "venous_blood_gas",
        "pending": "pending_tests",
        "pending tests": "pending_tests",
    }
    return aliases.get(label, re.sub(r"[^a-z0-9]+", "_", label).strip("_"))


def parse_full_blood_count(value: str, template_value: Any) -> Any:
    if not isinstance(template_value, dict):
        return value

    parsed = copy.deepcopy(template_value)
    component_patterns = {
        "white_cell_count": r"\b(?:WCC|white cell count)\s*([0-9.]+\s*(?:x|×)?\s*10\^?9/?L?)",
        "neutrophils": r"\b(?:neutrophils?|neuts?)\s*([0-9.]+\s*(?:x|×)?\s*10\^?9/?L?)",
        "haemoglobin": r"\b(?:Hb|haemoglobin)\s*([0-9.]+\s*g/?L?)",
        "platelets": r"\b(?:Plt|platelets?)\s*([0-9.]+\s*(?:x|×)?\s*10\^?9/?L?)",
    }
    for key, pattern in component_patterns.items():
        match = re.search(pattern, value, flags=re.I)
        if match:
            parsed[key] = match.group(1).strip()

    if all(child == "Not stated" for child in parsed.values()):
        parsed["white_cell_count"] = value
    return parsed


def merge_lab_value(existing: Any, key: str, value: str) -> Any:
    if key == "full_blood_count":
        return parse_full_blood_count(value, existing)
    if existing in (None, "Not stated"):
        return value
    if isinstance(existing, str):
        return f"{existing} {value}".strip()
    return value


def parse_auxiliary_investigations(lines: list[str], template_labs: dict[str, Any]) -> dict[str, Any]:
    auxiliary = {
        "imaging": [],
        "ecg": "Not stated",
        "laboratory_tests": blank_like_template(template_labs),
    }
    other_tests: list[str] = []

    for line in meaningful_lines(lines):
        lower = line.lower()
        if re.search(r"\b(cxr|chest x-?ray|x-?ray|ct|uss|ultrasound|mri)\b", lower):
            auxiliary["imaging"].append(line)
            continue
        if lower.startswith("ecg"):
            auxiliary["ecg"] = line
            continue

        match = (
            re.match(r"^(.+?\)):\s*(.*)$", line)
            or re.match(r"^([^:]+):\s*(.*)$", line)
        )
        if match:
            key = lab_key(match.group(1))
            value = match.group(2).strip() or line
            auxiliary["laboratory_tests"][key] = merge_lab_value(
                auxiliary["laboratory_tests"].get(key),
                key,
                value,
            )
        else:
            other_tests.append(line)

    if other_tests:
        existing = auxiliary["laboratory_tests"].get("pending_tests")
        joined = " ".join(other_tests)
        auxiliary["laboratory_tests"]["pending_tests"] = (
            joined if existing in (None, "Not stated") else f"{existing} {joined}"
        )
    return auxiliary


def parse_structured_note(cleaned_text: str, template_clinical_info: dict[str, Any]) -> dict[str, Any]:
    sections = split_sections(cleaned_text)
    structured = blank_like_template(template_clinical_info)

    patient_text = join_lines(sections.get("patient_information", []), default="")
    social_lines = sections.get("social_history", [])
    patient_info = parse_patient_information(
        sections.get("patient_information", []),
        social_lines,
    )

    structured["clerking_information"]["clerking_doctor"] = parse_doctor(
        sections.get("clerking_doctor", [])
    )
    structured["clerking_information"]["triage_nurse"] = parse_triage_nurse(cleaned_text)
    structured["clerking_information"]["admission_information"] = (
        parse_admission_information(patient_text, cleaned_text)
    )

    structured["patient_information"] = patient_info
    structured["chief_complaint"] = first_sentence_or_line(
        sections.get("presenting_complaint", [])
    )

    presenting_lines = sections.get("presenting_complaint", [])
    hpi_lines = sections.get("history_of_present_illness", [])
    structured["history_information"]["history_of_present_illness"] = parse_hpi(
        presenting_lines,
        hpi_lines,
    )
    structured["history_information"]["review_of_systems"] = parse_review_of_systems(
        sections.get("review_of_systems", [])
    )
    structured["history_information"]["past_medical_history"] = meaningful_lines(
        sections.get("past_medical_history", [])
    )
    structured["history_information"]["medication_history"] = meaningful_lines(
        sections.get("medication_history", [])
    )
    structured["history_information"]["allergy_history"] = join_lines(
        sections.get("allergy_history", [])
    )
    structured["history_information"]["personal_and_social_history"] = parse_social_history(
        social_lines,
        patient_info,
    )
    structured["history_information"]["family_history"] = meaningful_lines(
        sections.get("family_history", [])
    )

    structured["examination_information"]["physical_examination"] = parse_physical_examination(
        sections.get("physical_examination", [])
    )
    structured["examination_information"]["vital_signs"] = parse_vital_signs(
        sections.get("vital_signs", [])
    )
    structured["examination_information"]["auxiliary_investigations"] = (
        parse_auxiliary_investigations(
            sections.get("auxiliary_investigations", []),
            template_clinical_info["examination_information"]["auxiliary_investigations"]["laboratory_tests"],
        )
    )
    structured["preliminary_diagnosis"] = meaningful_lines(
        sections.get("preliminary_diagnosis", [])
    )
    plan_lines = [
        line for line in meaningful_lines(sections.get("management_plan", []))
        if not re.match(r"^(Nurse\b|NMC\b)", line)
    ]
    structured["management_plan"] = plan_lines

    return structured


def build_json_record(template: dict[str, Any], row: dict[str, str]) -> dict[str, Any]:
    cleaned_text = clean_note_text(row["clean_note_text"])
    record = {
        "case_id": row["clinical_note_id"].strip(),
        "note_subject": row["note_subject"].strip(),
        "note_type": row["note_type"].strip(),
        "clinical_information_input": parse_structured_note(
            cleaned_text,
            template["clinical_information_input"],
        ),
    }
    record["case_id"] = row["clinical_note_id"].strip()
    record["note_subject"] = row["note_subject"].strip()
    record["note_type"] = row["note_type"].strip()
    return record


def generate_files(excel_path: Path, template_path: Path, output_dir: Path) -> None:
    rows = read_xlsx_rows(excel_path)
    if len(rows) != 100:
        raise ValueError(f"Expected 100 data rows, found {len(rows)}")

    with template_path.open("r", encoding="utf-8") as handle:
        template = json.load(handle)

    for required_key in (
        "case_id",
        "note_subject",
        "note_type",
        "clinical_information_input",
    ):
        if required_key not in template:
            raise ValueError(f"Template missing key: {required_key}")

    output_dir.mkdir(parents=True, exist_ok=True)

    # Excel row 2 is already represented by clinical_data1.json.
    for file_number, row in enumerate(rows[1:], start=2):
        output_path = output_dir / f"clinical_data{file_number}.json"
        if output_path.name == "clinical_data1.json":
            raise RuntimeError("Refusing to overwrite clinical_data1.json")
        record = build_json_record(template, row)
        with output_path.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(record, handle, ensure_ascii=False, indent=2)
            handle.write("\n")


def missing_template_key_paths(template_value: Any, actual_value: Any, prefix: str = "") -> list[str]:
    missing: list[str] = []
    if not isinstance(template_value, dict):
        return missing
    if not isinstance(actual_value, dict):
        return [prefix or "<root>"]

    for key, child_template in template_value.items():
        child_prefix = f"{prefix}.{key}" if prefix else key
        if key not in actual_value:
            missing.append(child_prefix)
            continue
        missing.extend(
            missing_template_key_paths(child_template, actual_value[key], child_prefix)
        )
    return missing


def count_missing_values(value: Any, prefix: str = "") -> dict[str, int]:
    counts: dict[str, int] = {}
    if isinstance(value, dict):
        for key, child in value.items():
            child_prefix = f"{prefix}.{key}" if prefix else key
            for path, count in count_missing_values(child, child_prefix).items():
                counts[path] = counts.get(path, 0) + count
    elif isinstance(value, list):
        if not value:
            counts[prefix] = counts.get(prefix, 0) + 1
    elif isinstance(value, str) and value in {"", "Not stated"}:
        counts[prefix] = counts.get(prefix, 0) + 1
    return counts


def validate_files(
    excel_path: Path,
    template_path: Path,
    output_dir: Path,
) -> tuple[list[str], dict[str, Any]]:
    errors: list[str] = []
    rows = read_xlsx_rows(excel_path)
    summary: dict[str, Any] = {
        "generated_files": 0,
        "missing_value_counts": {},
    }

    try:
        with template_path.open("r", encoding="utf-8") as handle:
            template = json.load(handle)
    except Exception as exc:  # noqa: BLE001 - include JSON parse context in error list.
        errors.append(f"{template_path} is not valid JSON: {exc}")
        return errors, summary

    generated_paths = sorted(output_dir.glob("clinical_data*.json"))
    generated_without_template = [
        path for path in generated_paths if path.name != "clinical_data1.json"
    ]
    summary["generated_files"] = len(generated_without_template)
    if len(generated_without_template) != 99:
        errors.append(
            "Expected 99 generated files excluding clinical_data1.json, "
            f"found {len(generated_without_template)}"
        )

    for file_number, row in enumerate(rows[1:], start=2):
        path = output_dir / f"clinical_data{file_number}.json"
        if not path.exists():
            errors.append(f"Missing {path}")
            continue

        try:
            with path.open("r", encoding="utf-8") as handle:
                record = json.load(handle)
        except Exception as exc:  # noqa: BLE001 - include JSON parse context in error list.
            errors.append(f"{path} is not valid JSON: {exc}")
            continue

        clinical_info = record.get("clinical_information_input")
        if not isinstance(clinical_info, dict):
            errors.append(f"{path.name}: clinical_information_input is not an object")
            continue

        missing_keys = missing_template_key_paths(
            template["clinical_information_input"],
            clinical_info,
            "clinical_information_input",
        )
        for missing_key in missing_keys:
            errors.append(f"{path.name}: missing template key {missing_key}")

        expected_clinical_info = parse_structured_note(
            clean_note_text(row["clean_note_text"]),
            template["clinical_information_input"],
        )
        expected_values: dict[str, Any] = {
            "case_id": row["clinical_note_id"].strip(),
            "note_subject": row["note_subject"].strip(),
            "note_type": row["note_type"].strip(),
            "clinical_information_input": expected_clinical_info,
        }
        for key, expected_value in expected_values.items():
            actual_value = record.get(key)
            if actual_value != expected_value:
                excel_row = row["_excel_row_number"]
                errors.append(
                    f"{path.name}: {key} does not match Excel row {excel_row}"
                )

        for key, count in count_missing_values(clinical_info).items():
            summary["missing_value_counts"][key] = (
                summary["missing_value_counts"].get(key, 0) + count
            )

    return errors, summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate clinical_data JSON files from admission notes Excel."
    )
    parser.add_argument(
        "--excel",
        type=Path,
        default=Path("100_admission_notes.xlsx"),
        help="Path to the source Excel workbook.",
    )
    parser.add_argument(
        "--template",
        type=Path,
        default=Path("data/clinical_data/clinical_data1.json"),
        help="Path to the existing template JSON file.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/clinical_data"),
        help="Directory where generated JSON files should be written.",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Validate existing output files without regenerating them.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if not args.verify_only:
        generate_files(args.excel, args.template, args.output_dir)

    errors, summary = validate_files(args.excel, args.template, args.output_dir)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1

    missing_counts = summary["missing_value_counts"]
    most_common_missing = sorted(
        missing_counts.items(),
        key=lambda item: item[1],
        reverse=True,
    )[:10]

    print("Generated and validated clinical_data2.json through clinical_data100.json.")
    print(f"Generated/rebuilt files: {summary['generated_files']}")
    print("Validation errors: 0")
    if most_common_missing:
        print("Most common missing/unstated fields:")
        for path, count in most_common_missing:
            print(f"- {path}: {count}")
    else:
        print("Most common missing/unstated fields: none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
