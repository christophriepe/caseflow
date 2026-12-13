"""Turns a QuestionnaireResponse into FHIR R4 resources (SDC template-based extraction).

Generic: everything specific to a form is in its Questionnaire, nothing in this code. See README.md.
"""

from .extract import (
    Extracted,
    ExtractionError,
    build_bundle,
    check_templates,
    extract_resources,
    has_templates,
)

__all__ = [
    "Extracted",
    "ExtractionError",
    "build_bundle",
    "check_templates",
    "extract_resources",
    "has_templates",
]
