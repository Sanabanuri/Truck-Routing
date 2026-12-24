"""Input rules shared by tenant models and their serializers."""

from __future__ import annotations

import unicodedata

from django.core.exceptions import ValidationError


def plain_text(value: str) -> None:
    """Reject control characters (newlines, NUL, bidi overrides) in names and labels.

    Names end up in email subjects, map labels and exports; a stray newline or a
    right-to-left override there is a header-injection or spoofing vector.
    """
    for ch in value:
        if unicodedata.category(ch) in {"Cc", "Cf"} and ch not in "\u200c\u200d":  # ZWNJ/ZWJ shape Urdu and Arabic
            raise ValidationError("Use letters, numbers and punctuation only.", code="control_character")
