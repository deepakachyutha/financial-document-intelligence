"""A dependency-free teaching model: typed facts -> plan -> arithmetic -> citations.

The amounts below are illustrative, not extracted company results. This example
deliberately omits PDF parsing, retrieval, OCR, databases, APIs and an LLM.
Run: python examples/minimal_engine.py
"""

import json
from dataclasses import dataclass
from decimal import Decimal, localcontext


@dataclass(frozen=True)
class Fact:
    amount: Decimal
    metric: str
    year: int
    currency: str
    scale: Decimal
    source: str
    page: int


def calculate_margin(facts: dict[str, Fact], income_id: str, revenue_id: str) -> dict:
    """Select operands by reference and refuse incompatible or missing evidence."""
    if income_id not in facts or revenue_id not in facts:
        return {"status": "insufficient_evidence"}
    income, revenue = facts[income_id], facts[revenue_id]
    if (income.metric, revenue.metric) != ("operating_income", "revenue"):
        return {"status": "invalid_metric"}
    if (income.year, income.currency, income.source) != (
        revenue.year,
        revenue.currency,
        revenue.source,
    ):
        return {"status": "incompatible_operands"}
    if not all(
        fact.amount.is_finite() and fact.scale.is_finite() and fact.scale > 0
        for fact in (income, revenue)
    ):
        return {"status": "invalid_number"}
    with localcontext() as context:
        context.prec = 40
        numerator = income.amount * income.scale
        denominator = revenue.amount * revenue.scale
        if denominator == 0:
            return {"status": "invalid_calculation"}
        value = numerator / denominator * 100
    return {
        "status": "answered",
        "year": income.year,
        "value": str(value),
        "unit": "percent",
        "formula": f"({numerator} / {denominator}) * 100",
        "citations": [
            {"fact_id": ref, "source": facts[ref].source, "page": facts[ref].page}
            for ref in (income_id, revenue_id)
        ],
    }


def main() -> None:
    facts = {
        "income_2023": Fact(
            Decimal("40"), "operating_income", 2023, "USD", Decimal("1000000"), "example-report", 10
        ),
        "revenue_2023": Fact(
            Decimal("100"), "revenue", 2023, "USD", Decimal("1000000"), "example-report", 10
        ),
        "income_2022": Fact(
            Decimal("30"), "operating_income", 2022, "USD", Decimal("1000000"), "example-report", 10
        ),
        "revenue_2022": Fact(
            Decimal("100"), "revenue", 2022, "USD", Decimal("1000000"), "example-report", 10
        ),
    }
    current = calculate_margin(facts, "income_2023", "revenue_2023")
    previous = calculate_margin(facts, "income_2022", "revenue_2022")
    missing = calculate_margin(facts, "income_2030", "revenue_2030")
    mixed = calculate_margin(facts, "income_2023", "revenue_2022")
    assert current["value"] == "40.0" and previous["value"] == "30.0"
    assert missing["status"] == "insufficient_evidence"
    assert mixed["status"] == "incompatible_operands"
    print(
        json.dumps(
            {
                "current": current,
                "previous": previous,
                "change_percentage_points": str(
                    Decimal(current["value"]) - Decimal(previous["value"])
                ),
                "missing_evidence": missing,
                "wrong_period": mixed,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
