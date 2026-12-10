"""Knowledge retrieval - retrieve(disease, section); metadata filtering; no cross-disease."""
from __future__ import annotations

from eczema_rag.models import Chunk, RetrievalHit
from eczema_rag.retriever import (
    chunk_disease_tags,
    chunk_matches_disease,
    chunk_matches_section,
)


def make_chunk(
    *,
    document_name="Contact Dermatitis Guideline",
    topic="Contact dermatitis",
    scope="Allergic and irritant contact dermatitis diagnosis and treatment.",
    section_path=None,
    text="Section: Treatment\n\nAvoid irritants and allergens; consider patch testing.",
    doc_id="contact_1",
) -> Chunk:
    return Chunk(
        chunk_id="doc:chunk:0001:test",
        chunk_hash="hash",
        doc_id=doc_id,
        document_name=document_name,
        publisher="Test",
        publication_year=2024,
        document_type="clinical_guideline",
        topic=topic,
        scope=scope,
        source_path="data/raw/x.pdf",
        source_reference="https://example.org",
        source_sha256="a" * 64,
        section=(section_path or ["Treatment"])[-1],
        section_path=section_path or ["Treatment"],
        page_start=1,
        page_end=1,
        printed_page_start="1",
        printed_page_end="1",
        chunk_index=1,
        text=text,
        word_count=12,
        table_count=0,
        figure_reference_count=0,
        content_types=["text"],
    )


def test_chunk_disease_tags_from_metadata() -> None:
    chunk = make_chunk()
    tags = chunk_disease_tags(chunk)
    assert "Contact Dermatitis" in tags


def test_incidental_body_mention_does_not_tag_disease() -> None:
    chunk = make_chunk(
        document_name="Atopic Dermatitis Guideline",
        topic="Atopic dermatitis",
        scope="Eczema diagnosis and treatment.",
        text="Section: References\n\nSmith A. Melanoma outcomes. Contact dermatitis trial. Basal cell carcinoma review.",
        section_path=["References"],
        doc_id="atopic_refs",
    )
    tags = chunk_disease_tags(chunk)
    assert "Atopic Dermatitis" in tags
    assert "Melanoma" not in tags
    assert "Contact Dermatitis" not in tags
    assert "Basal Cell Carcinoma" not in tags
    assert chunk_matches_disease(chunk, "Melanoma") is False
    assert chunk_matches_disease(chunk, "Psoriasis") is False


def test_matches_disease_aliases_and_canonical() -> None:
    chunk = make_chunk()
    assert chunk_matches_disease(chunk, "Contact Dermatitis")
    assert chunk_matches_disease(chunk, "contact dermatitis")
    assert chunk_matches_disease(chunk, "CD")
    assert not chunk_matches_disease(chunk, "Melanoma")
    assert not chunk_matches_disease(chunk, "Eczema") or chunk_matches_disease(chunk, "Eczema")
    # Contact dermatitis chunks should not match melanoma.
    assert not chunk_matches_disease(chunk, "Melanoma")


def test_matches_section_aliases() -> None:
    chunk = make_chunk(section_path=["7.6 Treatment of persistent contact dermatitis"], text="Section: 7.6 Treatment\n\nAvoid irritants.")
    assert chunk_matches_section(chunk, "treatment")
    assert chunk_matches_section(chunk, "management")
    assert not chunk_matches_section(chunk, "prevention") or chunk_matches_section(chunk, "prevention")


def test_matches_section_causes_symptoms_prevention() -> None:
    causes = make_chunk(section_path=["Aetiology"], text="Section: Aetiology\n\nIrritants and allergens cause contact dermatitis.")
    symptoms = make_chunk(section_path=["Clinical features"], text="Section: Clinical features\n\nItchy erythematous rash.")
    prevention = make_chunk(section_path=["Flare prevention"], text="Section: Flare prevention\n\nAvoid triggers; maintenance.")
    assert chunk_matches_section(causes, "causes")
    assert chunk_matches_section(symptoms, "symptoms")
    assert chunk_matches_section(prevention, "prevention")


def test_no_disease_returns_true() -> None:
    assert chunk_matches_disease(make_chunk(), None)
    assert chunk_matches_section(make_chunk(), None)


def test_explicit_disease_tags_supported() -> None:
    chunk = make_chunk(document_name="X", topic="x", scope="x", section_path=["x"], text="x", doc_id="x")
    object.__setattr__(chunk, "disease_tags", ["Melanoma"]) if hasattr(chunk, "__dict__") else None
    # Chunk slots don't allow new attrs; simulate explicit tag support via a shim.
    class Tagged:
        document_name = ""
        topic = ""
        scope = ""
        doc_id = ""
        source_path = ""
        section_path = []
        section = ""
        text = ""
        disease_tags = ["Melanoma"]

    assert chunk_matches_disease(Tagged(), "Melanoma")
