"""Skin-image inference service for Derma Assistant.

Research prototype API. The reference checkpoint shipped here is a 3-class
(AD/SD/CD) ConvNeXtV2 example; replace it with a checkpoint trained on the full
disease list in config/diseases.json to cover all skin diseases. Predictions
are retrieval hints, not diagnoses.
"""
