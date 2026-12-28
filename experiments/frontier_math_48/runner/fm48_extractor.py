"""Final-submission extractor for FRONTIER_MATH_48 (AST assert == 0).

Extracts the content enclosed by `<<<FINAL_SUBMISSION>>>` ... `<<<END_FINAL_SUBMISSION>>>`.
When delimiters are missing or malformed, preserves the original text verbatim under
`extraction_status = "FALLBACK_FULL"`.
"""

from __future__ import annotations

import re
from typing import Any, Dict

START_TAG = "<<<FINAL_SUBMISSION>>>"
END_TAG = "<<<END_FINAL_SUBMISSION>>>"

_TAG_BLOCK_RE = re.compile(
    re.escape(START_TAG) + r"(.*?)" + re.escape(END_TAG),
    re.DOTALL,
)


def extract_final_submission(raw_text: str) -> Dict[str, Any]:
    """Extract final submission block or fall back verbatim without modifying text."""
    if not isinstance(raw_text, str):
        raise TypeError(f"raw_text must be str, got {type(raw_text).__name__}")

    matches = list(_TAG_BLOCK_RE.finditer(raw_text))
    if matches:
        # Use the last well-formed block so any earlier mention in reasoning does not shadow final output
        extracted = matches[-1].group(1).strip()
        if extracted:
            return {
                "extracted_text": extracted,
                "extraction_status": "TAG_EXTRACTED",
                "tag_ok": True,
                "match_count": len(matches),
            }

    return {
        "extracted_text": raw_text,
        "extraction_status": "FALLBACK_FULL",
        "tag_ok": False,
        "match_count": len(matches),
    }
