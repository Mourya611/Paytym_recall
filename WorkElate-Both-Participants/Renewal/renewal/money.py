"""Money line parsing, annualisation, and exact half-away-from-zero integer division."""
import re

_VALID_TERMS = frozenset({"month", "year", "once"})
_MONEY_LINE_RE = re.compile(r"^([^|]+?)\s*\|\s*INR\s+(-?[\d,]+)\s*\|\s*(\w+)\s*$")


def parse_money_line(
    text: str,
    label: str,
    *,
    annual: bool = True,
    required: bool = False,
) -> int:
    """Parse a single `Label | INR <amount> | month|year|once` line as integer INR."""
    for raw_line in text.splitlines():
        if "|" not in raw_line:
            continue
        head = raw_line.split("|", 1)[0].strip()
        if head != label:
            continue
        m = _MONEY_LINE_RE.match(raw_line.strip())
        if not m:
            raise ValueError(f"Malformed money line for {label!r}: {raw_line!r}")
        amount_str, term = m.group(2), m.group(3)
        if term not in _VALID_TERMS:
            raise ValueError(f"Unknown money term {term!r} for {label!r}")
        # Validate digits/commas form
        if not re.fullmatch(r"-?(?:\d+,)*\d+", amount_str):
            raise ValueError(f"Malformed INR amount {amount_str!r} for {label!r}")
        value = int(amount_str.replace(",", ""))
        if annual:
            if term == "month":
                return value * 12
            if term == "year":
                return value
            raise ValueError(f"Unexpected one-time term {term!r} for annual line {label!r}")
        if term != "once":
            raise ValueError(f"Expected 'once' term for {label!r}, got {term!r}")
        return value

    if required:
        raise ValueError(f"Missing required money line: {label!r}")
    return 0


def rdiv(numerator: int, denominator: int) -> int:
    """Integer division rounded to nearest integer, halves away from zero."""
    if denominator == 0:
        raise ZeroDivisionError("Division by zero in rdiv")
    sign = -1 if (numerator < 0) ^ (denominator < 0) else 1
    q, r = divmod(abs(numerator), abs(denominator))
    if 2 * r >= abs(denominator):
        q += 1
    return sign * q
