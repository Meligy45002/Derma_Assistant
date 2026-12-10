"""Scope checker - all skin diseases in scope, fail-closed otherwise (not eczema-only)."""
from __future__ import annotations

import json

from eczema_rag.Gemini_Scope_Checker import SCOPE_SYSTEM_PROMPT, GeminiScopeChecker, ScopeDecision


class BrokenModels:
    def generate_content(self, **kwargs):
        raise RuntimeError("scope provider unavailable")


class BrokenClient:
    models = BrokenModels()


class FakeModels:
    def __init__(self, payload):
        self.payload = payload
        self.kwargs = None

    def generate_content(self, **kwargs):
        self.kwargs = kwargs
        return type("Resp", (), {"text": json.dumps(self.payload)})()


class FakeClient:
    def __init__(self, payload):
        self.models = FakeModels(payload)


def checker_with_broken_provider() -> GeminiScopeChecker:
    checker = object.__new__(GeminiScopeChecker)
    checker.client = BrokenClient()
    checker.model_name = "test"
    checker.confidence_threshold = 0.70
    return checker


def checker_without_provider() -> GeminiScopeChecker:
    checker = object.__new__(GeminiScopeChecker)
    checker.client = None
    checker.model_name = "test"
    checker.confidence_threshold = 0.70
    return checker


SKIN_QUESTIONS = [
    # original eczema scope
    "A child has an itchy rash; what diagnostic criteria confirm atopic eczema?",
    "How should contact dermatitis be treated?",
    "What triggers atopic dermatitis flares?",
    # expanded all-skin-disease scope
    "What causes psoriasis?",
    "How is acne treated?",
    "What is vitiligo?",
    "What are red flags for melanoma?",
    "What are symptoms of scabies?",
    "How do I treat tinea corporis?",
    "What causes alopecia areata?",
    "Is this basal cell carcinoma dangerous?",
    "What helps with seborrheic dermatitis?",
    "What are signs of actinic keratosis?",
    "How is squamous cell carcinoma treated?",
    "What is a melanocytic nevus?",
    "Is my rash a fungal infection?",
    "What skin care helps dermatitis?",
    "Tell me about benign keratosis-like lesion",
    "What causes vascular lesion?",
    "What is dermatofibroma?",
    # Arabic
    "ما هي أعراض الإكزيما؟",
    "علاج حب الشباب",
    "ما هو الميلانوما؟",
    "هل هذه سعفة؟",
    "التهاب الجلد التماسي",
]

OUT_OF_SCOPE_QUESTIONS = [
    "What is the current stock price?",
    "What is the capital of France?",
    "Write me a poem about the sea",
    "Explain quantum computing",
    "What is the weather tomorrow?",
    "Can you debug my JavaScript code?",
    "What medication treats my heart disease?",   # non-skin condition
    "Explain my kidney stones",
    "What is lung cancer treatment?",             # cancer, but not skin
    "hello",
    "",
]


def test_obvious_skin_questions_have_safe_fallback_when_scope_model_fails() -> None:
    checker = checker_with_broken_provider()
    for question in SKIN_QUESTIONS:
        if not question:
            continue
        decision = checker.check(question)
        assert decision.in_scope is True, question
        assert decision.status == "fallback_keyword_match", question


def test_unrelated_questions_remain_blocked_when_scope_model_fails() -> None:
    checker = checker_with_broken_provider()
    for question in OUT_OF_SCOPE_QUESTIONS:
        decision = checker.check(question)
        assert decision.in_scope is False, question
        if question:
            assert decision.status.startswith("scope_check_error"), question
        else:
            assert decision.status == "invalid_question"


def test_no_provider_uses_strict_local_keyword_check() -> None:
    checker = checker_without_provider()
    assert checker.check("What is melanoma?").in_scope is True
    assert checker.check("What is melanoma?").status == "fallback_keyword_match"
    assert checker.check("What is the stock price?").in_scope is False
    assert checker.check("What is the stock price?").status == "scope_check_unavailable"


def test_confidence_below_threshold_is_out_of_scope() -> None:
    checker = object.__new__(GeminiScopeChecker)
    checker.client = FakeClient({"in_scope": True, "confidence": 0.5, "reason": "weak"})
    checker.model_name = "test"
    checker.confidence_threshold = 0.70
    decision = checker.check("What causes scabies?")
    assert decision.in_scope is False
    assert decision.status == "uncertain"


def test_llm_in_scope_for_any_skin_disease() -> None:
    checker = object.__new__(GeminiScopeChecker)
    checker.client = FakeClient({"in_scope": True, "confidence": 0.99, "reason": "skin disease"})
    checker.model_name = "test"
    checker.confidence_threshold = 0.70
    for question in ("What causes psoriasis?", "Is my mole changing?", "How is vitiligo treated?"):
        assert checker.check(question).in_scope is True


def test_llm_out_of_scope_blocked() -> None:
    checker = object.__new__(GeminiScopeChecker)
    checker.client = FakeClient({"in_scope": False, "confidence": 0.99, "reason": "unrelated"})
    checker.model_name = "test"
    checker.confidence_threshold = 0.70
    assert checker.check("What is the stock price?").in_scope is False


def test_prompt_covers_all_skin_diseases_not_only_eczema() -> None:
    prompt = SCOPE_SYSTEM_PROMPT.casefold()
    assert "not limited to eczema" in prompt or "not only eczema" in prompt or "all skin diseases" in prompt
    for name in ("melanoma", "psoriasis", "vitiligo", "scabies", "tinea", "acne", "alopecia", "keratosis", "dermatitis", "carcinoma", "nevus"):
        assert name in prompt, name
    assert "eczema" in prompt
    for disease in __import__("eczema_rag.diseases", fromlist=["DISEASE_NAMES"]).DISEASE_NAMES:
        assert disease.casefold() in prompt, disease


def test_scope_decision_shape() -> None:
    decision = ScopeDecision(in_scope=True, confidence=0.9, reason="x", status="ok")
    data = decision.to_dict()
    assert data == {"in_scope": True, "confidence": 0.9, "reason": "x", "status": "ok"}
