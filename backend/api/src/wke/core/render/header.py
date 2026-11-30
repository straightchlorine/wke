"""The provenance notice that renders above the first section."""

from __future__ import annotations

PROVENANCE_NOTICE = (
    "Passages are quoted from the pinned revision. A summary is shown only "
    "where the model produced one, labelled as model output."
)

# only the display name of the model
RATING_MODEL_NAME = "gemma-4-E4B-it"
SELECTION_NOTICE = f"Passages chosen by a model rating ({RATING_MODEL_NAME})."
