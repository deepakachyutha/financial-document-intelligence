"""Conservative parsing of English-format financial cells; missing never means zero."""

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

MISSING = {"", "-", "--", "—", "–", "n/a", "na", "nm", "n.m.", "not applicable"}
NUMBER = re.compile(r"^[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$|^[+-]?\.\d+$")


@dataclass(frozen=True)
class ParsedNumber:
    value: Decimal
    percent: bool
    currency: str | None


def parse_number(raw: str) -> ParsedNumber | None:
    if len(raw) > 100:
        return None
    text = raw.strip().replace("\u2212", "-").replace("\u00a0", " ")
    if text.lower() in MISSING:
        return None
    # Remove only explicit trailing footnote markers, never arbitrary digits.
    text = re.sub(r"\s*(?:\[[a-zA-Z0-9]+\]|[*†‡]+)$", "", text).strip()
    currency = None
    for symbol, code in (("US$", "USD"), ("$", "USD"), ("€", "EUR"), ("£", "GBP")):
        if symbol in text:
            if text.count(symbol) != 1:
                return None
            currency = code
            text = text.replace(symbol, "").strip()
            break
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1].strip()
    percent = text.endswith("%")
    if percent:
        text = text[:-1].strip()
    if not NUMBER.fullmatch(text) or (negative and text.startswith(("-", "+"))):
        return None
    try:
        value = Decimal(text.replace(",", ""))
    except InvalidOperation:
        return None
    if not value.is_finite() or abs(value) > Decimal("1e24"):
        return None
    return ParsedNumber(-value if negative else value, percent, currency)


def scale_from_context(text: str) -> Decimal:
    text = text.lower()
    for term, scale in (("billions", "1000000000"), ("millions", "1000000"), ("thousands", "1000")):
        if re.search(rf"\b(?:in|amounts in|dollars in)\s+{term}\b", text) or re.search(
            rf"(?:^|[\n(])\s*{term}\s*(?=[,;)\n]|$)", text
        ):
            return Decimal(scale)
    return Decimal(1)


def display_decimal(value: Decimal, places: int = 2) -> str:
    from decimal import ROUND_HALF_UP, localcontext

    with localcontext() as ctx:
        ctx.prec = 50
        rounded = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
        if rounded == 0:
            rounded = abs(rounded)
        return f"{rounded:,.{places}f}"
