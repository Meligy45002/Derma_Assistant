"""Derma Assistant - multi-agent skin-disease triage & referral.

Extension of the original Eczema_RAG_CDS architecture (citation-preserving
clinical RAG + agents) from eczema-only scope to ALL skin diseases listed in
config/diseases.json. Change diseases and data, not architecture.
"""

from .pipeline import IngestionPipeline, PipelineResult

__all__ = ["IngestionPipeline", "PipelineResult"]
__version__ = "1.0.0"
