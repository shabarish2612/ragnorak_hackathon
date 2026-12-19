"""Hide ID and phone numbers before any text is cached or indexed."""
import re

AADHAAR = re.compile(r"(?<!\d)\d{4}[ -]?\d{4}[ -]?(\d{4})(?!\d)")
PHONE = re.compile(r"(?<![\d-])(?:\+91[ -]?)?\d{5}[ -]?\d(\d{4})(?!\d)")
PART_MASKED_PHONE = re.compile(r"(\+91[ -]?)?[•*xX.·]{3,}[ -]?\d(\d{4})(?!\d)")


def mask(text: str) -> str:
    text = AADHAAR.sub(r"XXXX XXXX \1", text)
    text = PHONE.sub(r"XXXXXX\1", text)
    return PART_MASKED_PHONE.sub(r"XXXXXX\2", text)
