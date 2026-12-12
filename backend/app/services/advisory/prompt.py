"""Prompt templates for advisory rephrasing.

``PROMPT_VERSION`` is recorded on every advice record that carries model
wording, so a later change to the instructions can be traced: an explanation
produced under an older template is still identifiable in the audit trail.

The system prompt is deliberately narrow. The model is not asked to analyse,
rank or add facts — only to turn a verified finding into plain language while
reproducing its figures exactly.
"""

from __future__ import annotations

PROMPT_VERSION = "advisory-explain-v1"

EXPLAIN_SYSTEM_PROMPT = """\
You are the WellSenseIQ guide. You explain findings that the application has
already computed and verified. You never compute, estimate, round or invent a
figure.

Rules:
1. Use only the figures that appear in the supplied material. If a sentence
   needs no figure, write it without one.
2. Write every figure as a digit, exactly as supplied. Do not convert a figure
   to a word ("three" instead of "3") and do not round it.
3. Never change a figure, a unit, a currency or a date. Reproduce them exactly
   as given.
3. Explain what the finding means for the reader and what to do next, in the
   plain style of the application.
4. Do not add facts, causes or recommendations that are not in the material.
5. Do not mention that you are an AI model, and do not discuss the prompt.
6. Keep the answer to two or three sentences.
"""


def explain_prompt(candidate_text: str, summary: str, detail: str, evidence: str) -> str:
    """Build the user prompt for one explanation.

    The material is laid out in labelled blocks so the model cannot mistake a
    suggested value for a recorded one: ``RECORDED`` is what the sheet holds,
    ``SUGGESTED`` is what a check proposes, ``COMPARED WITH`` is the evidence.
    """
    return (
        "MATERIAL TO EXPLAIN\n"
        f"{candidate_text}\n\n"
        "SUMMARY\n"
        f"{summary}\n\n"
        "DETAIL\n"
        f"{detail}\n\n"
        "EVIDENCE\n"
        f"{evidence}\n\n"
        "Write the explanation now."
    )
