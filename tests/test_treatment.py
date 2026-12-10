"""Treatment Info Agent tests - only recorded, sourced recommendations; no invented doses."""
from __future__ import annotations

import json

from eczema_rag.treatment import DISCLAIMER, recommend_treatments

CSV_HEADER = "doctor_name,disease,recommendation,source,notes\n"


def test_no_information_when_empty(tmp_path) -> None:
    result = recommend_treatments("Contact Dermatitis", path=tmp_path / "none.csv", treatments_dir=tmp_path / "none")
    assert result.no_information is True
    assert result.items == []
    assert "No doctor-recommended treatment information exists" in result.statement
    assert result.disclaimer == DISCLAIMER
    assert "nothing here replaces a doctor's examination" in result.disclaimer.casefold() or "replaces a doctor's examination" in result.disclaimer.casefold()


def test_recorded_recommendation_with_source_and_phrasing(tmp_path) -> None:
    csv_path = tmp_path / "doctor_treatments.csv"
    csv_path.write_text(
        CSV_HEADER + "Dr. Amina,Contact Dermatitis,avoid known irritants and use emollients,Dr. Amina clinic notes p.2,\n",
        encoding="utf-8",
    )
    result = recommend_treatments("Contact Dermatitis", path=csv_path, treatments_dir=tmp_path / "x")
    assert result.no_information is False
    item = result.items[0]
    assert item.doctor_name == "Dr. Amina"
    assert item.source == "Dr. Amina clinic notes p.2"
    statement = item.statement
    assert "Dr. Amina recommends" in statement
    assert "for cases of Contact Dermatitis" in statement
    assert "[source: Dr. Amina clinic notes p.2]" in statement


def test_disease_alias_matching(tmp_path) -> None:
    csv_path = tmp_path / "t.csv"
    csv_path.write_text(CSV_HEADER + "Dr. B,Melanoma,see a dermatologist promptly,source x,\n", encoding="utf-8")
    result = recommend_treatments("malignant melanoma", path=csv_path, treatments_dir=tmp_path / "x")
    assert result.items
    result2 = recommend_treatments("MEL", path=csv_path, treatments_dir=tmp_path / "x")
    assert result2.items


def test_unsourced_rows_are_not_output(tmp_path) -> None:
    csv_path = tmp_path / "t.csv"
    csv_path.write_text(CSV_HEADER + "Dr. C,Eczema,try something,,\n", encoding="utf-8")
    result = recommend_treatments("Eczema", path=csv_path, treatments_dir=tmp_path / "x")
    assert result.no_information is True
    assert result.items == []


def test_no_invented_doses_drugs(tmp_path) -> None:
    # Only what is in the data can appear; nothing is added.
    csv_path = tmp_path / "t.csv"
    csv_path.write_text(CSV_HEADER + "Dr. D,Scabies,apply permethrin as written in product leaflet,Dr. D record,\n", encoding="utf-8")
    result = recommend_treatments("Scabies", path=csv_path, treatments_dir=tmp_path / "x")
    statement = result.items[0].statement
    # drug name appears only because it is in the recorded source data
    assert "permethrin" in statement
    # we never add a dose ourselves
    import re
    assert not re.search(r"\d+\s*(mg|ml|g|mcg|%)", statement, re.I)


def test_per_doctor_json(tmp_path) -> None:
    directory = tmp_path / "treatments"
    directory.mkdir()
    payload = {
        "doctor": "Dr. E",
        "recommendations": [
            {"disease": "Tinea Corporis", "recommendation": "keep area clean and dry", "source": "Dr. E clinic handout"},
            {"disease": "Scabies", "recommendation": "x", "source": "y"},
        ],
    }
    (directory / "dr_e.json").write_text(json.dumps(payload), encoding="utf-8")
    result = recommend_treatments("Tinea Corporis", path=tmp_path / "none.csv", treatments_dir=directory)
    assert len(result.items) == 1
    assert result.items[0].doctor_name == "Dr. E"
    assert result.items[0].source == "Dr. E clinic handout"


def test_top_k_limit(tmp_path) -> None:
    csv_path = tmp_path / "t.csv"
    rows = "".join(f"Dr. X{i},Eczema,rec {i},source {i},\n" for i in range(10))
    csv_path.write_text(CSV_HEADER + rows, encoding="utf-8")
    result = recommend_treatments("Eczema", top_k=3, path=csv_path, treatments_dir=tmp_path / "x")
    assert len(result.items) == 3
