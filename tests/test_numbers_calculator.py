from decimal import Decimal

import pytest
from pydantic import ValidationError

from finintel.calculator import CalculationError, execute
from finintel.domain import Operand, Plan, Step
from finintel.numbers import display_decimal, parse_number
from finintel.planning import deterministic_plan
from finintel.service import validate_plan


@pytest.mark.parametrize(
    "raw,value,percent",
    [
        ("$ 1,234.50", "1234.50", False),
        ("(1,200)", "-1200", False),
        ("−42", "-42", False),
        ("12.5%", "12.5", True),
        ("$ (25)", "-25", False),
        ("0", "0", False),
        (".25", ".25", False),
        ("125*", "125", False),
    ],
)
def test_parse_valid(raw, value, percent):
    result = parse_number(raw)
    assert result.value == Decimal(value)
    assert result.percent is percent


@pytest.mark.parametrize(
    "raw", ["", "—", "N/A", "1,23", "NaN", "1e309", "(-5)", "12 million", "1 234", "2.3.4"]
)
def test_parse_missing_or_ambiguous(raw):
    assert parse_number(raw) is None


def test_margin_and_percentage_points(corpus):
    plan = deterministic_plan(
        "What was Acme operating margin in 2023 compared with 2022?", list(corpus.facts), "Acme"
    )
    result = execute(plan, {f.fact_id: f for f in corpus.facts})
    assert [c.result.value for c in result] == [Decimal(15), Decimal(20), Decimal(-5)]
    assert result[-1].result.unit == "percentage_points"
    assert len(result[-1].result.fact_ids) == 4


def one_step(operation, refs):
    return Plan(
        steps=(
            Step(
                step_id="result",
                operation=operation,
                label="test",
                operands=tuple(Operand(kind="fact", ref=ref) for ref in refs),
            ),
        ),
        output_steps=("result",),
    )


def test_scale_normalization(corpus):
    facts = {f.fact_id: f for f in corpus.facts}
    facts["total_revenue_2023"] = facts["total_revenue_2023"].model_copy(
        update={"value": Decimal("0.2"), "scale": Decimal("1000000000")}
    )
    answer = execute(
        one_step("ratio_percent", ["operating_income_2023", "total_revenue_2023"]), facts
    )
    assert answer[0].result.value == 15


def test_rejects_zero_denominator(corpus):
    facts = {f.fact_id: f for f in corpus.facts}
    facts["total_revenue_2023"] = facts["total_revenue_2023"].model_copy(
        update={"value": Decimal(0)}
    )
    with pytest.raises(CalculationError, match="zero"):
        execute(one_step("ratio_percent", ["operating_income_2023", "total_revenue_2023"]), facts)


def test_rejects_currency_mismatch(corpus):
    facts = {f.fact_id: f for f in corpus.facts}
    facts["total_revenue_2023"] = facts["total_revenue_2023"].model_copy(update={"currency": "EUR"})
    with pytest.raises(CalculationError, match="currencies"):
        execute(one_step("ratio_percent", ["operating_income_2023", "total_revenue_2023"]), facts)


def test_rejects_period_mismatch(corpus):
    facts = {f.fact_id: f for f in corpus.facts}
    with pytest.raises(CalculationError, match="periods"):
        validate_plan(
            one_step("ratio_percent", ["operating_income_2023", "total_revenue_2022"]),
            facts,
            corpus,
        )


def test_rejects_unknown_facts(corpus):
    with pytest.raises(CalculationError, match="Unknown"):
        execute(one_step("identity", ["imagined"]), {f.fact_id: f for f in corpus.facts})


def test_rejects_code_or_literal_operand():
    with pytest.raises(ValidationError):
        Operand(kind="literal", ref="__import__('os').system('echo unsafe')")
    with pytest.raises(ValidationError):
        Step(
            step_id="x", operation="exec", operands=(Operand(kind="fact", ref="x"),), label="unsafe"
        )


def test_rejects_forward_references():
    plan = Plan(
        steps=(
            Step(
                step_id="x",
                operation="identity",
                label="x",
                operands=(Operand(kind="step", ref="later"),),
            ),
        ),
        output_steps=("x",),
    )
    with pytest.raises(CalculationError, match="earlier"):
        execute(plan, {})


def test_rounding_is_explicit():
    assert display_decimal(Decimal("1.005")) == "1.01"
    assert display_decimal(Decimal("-0.0001")) == "0.00"


@pytest.mark.parametrize(
    "context,expected",
    [
        ("(millions, except per share data)", "1000000"),
        ("(thousands)", "1000"),
        ("STATEMENTS\nBillions\n2023 2022", "1000000000"),
        ("(In millions, except per share data)", "1000000"),
        ("Millions of customers visit our stores", "1"),
        ("We invested millions in equipment", "1"),
    ],
)
def test_explicit_scale_headers_without_in(context, expected):
    from finintel.numbers import scale_from_context

    assert scale_from_context(context) == Decimal(expected)
