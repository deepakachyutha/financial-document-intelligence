"""A deliberately narrow deterministic planner for the demonstrator."""

import re
from dataclasses import dataclass

from finintel.domain import Fact, Operand, Plan, Step


@dataclass
class PlanningFailure(Exception):
    status: str
    reason: str


ALIASES = {
    "revenue": {
        "revenue",
        "revenues",
        "total revenue",
        "total revenues",
        "net revenue",
        "net operating revenues",
        "net sales",
        "total net sales",
    },
    "operating_income": {"operating income", "income from operations", "operating profit"},
    "net_income": {"net income", "net earnings", "consolidated net income"},
    "gross_profit": {"gross margin", "gross profit"},
}


def canonical_metric(metric: str) -> str | None:
    normalized = re.sub(r"\s+", " ", metric.lower()).strip(" :*")
    return next((name for name, aliases in ALIASES.items() if normalized in aliases), None)


def _select(facts: list[Fact], metric: str, year: int) -> Fact:
    candidates = [
        f
        for f in facts
        if canonical_metric(f.metric) == metric
        and f.year == year
        and f.scope == "consolidated_income_statement"
        and f.unit == "money"
    ]
    if not candidates:
        raise PlanningFailure(
            "insufficient_evidence",
            f"No supported consolidated {metric.replace('_', ' ')} for {year} was retrieved.",
        )
    signatures = {(f.value * f.scale, f.currency) for f in candidates}
    if len(signatures) > 1:
        raise PlanningFailure(
            "needs_clarification",
            f"Conflicting {metric.replace('_', ' ')} figures for {year} require a report/version choice.",
        )
    return sorted(candidates, key=lambda f: f.fact_id)[0]


def deterministic_plan(question: str, facts: list[Fact], company: str) -> Plan:
    text = question.lower().replace("’", "'")
    if any(
        term in text
        for term in (
            "segment",
            "azure",
            "intelligent cloud",
            "non-gaap",
            "adjusted",
            "quarter",
            "forecast",
        )
    ):
        raise PlanningFailure(
            "unsupported_question",
            "This local planner supports annual consolidated figures, not segments, adjusted figures, quarters or forecasts.",
        )
    possessive = re.search(r"([a-z][a-z .&-]+)'s", text)
    if possessive and company.lower() not in possessive.group(1):
        raise PlanningFailure(
            "needs_clarification", "The company in the question does not match the selected report."
        )
    # Fail closed on unrecognized subject words rather than answering another company's question.
    permitted = set(
        "what was were is are the a an of in for and how did does it change changed from to compared with between versus vs year fiscal annual consolidated financial statement figures support that calculation calculate show me its by operating income margin revenue net profit gross total sales earnings growth percentage percent point points difference increase decrease ratio relative please".split()
    )
    permitted.update(re.findall(r"[a-z]+", company.lower()))
    tokens = set(re.findall(r"[a-z]+", text.replace("'s", "")))
    if tokens - permitted:
        raise PlanningFailure(
            "unsupported_question",
            "The local planner could not confidently interpret this question. Use the documented margin/revenue templates or configure the LLM planner.",
        )
    years = list(dict.fromkeys(int(y) for y in re.findall(r"\b(?:19|20)\d{2}\b", text)))
    if not 1 <= len(years) <= 2:
        raise PlanningFailure(
            "needs_clarification", "Specify one fiscal year, or two fiscal years to compare."
        )
    years.sort(reverse=True)
    margin = "margin" in text
    metric_families = sum(
        bool(re.search(pattern, text))
        for pattern in (
            r"\boperating\b",
            r"\bnet (?:income|profit|earnings|margin)\b",
            r"\bgross\b",
        )
    )
    if metric_families > 1:
        raise PlanningFailure(
            "unsupported_question", "Ask about one income or margin metric at a time."
        )
    metric = (
        "operating_income"
        if "operating" in text
        else "net_income"
        if re.search(r"net (?:income|profit|earnings|margin)", text)
        else "gross_profit"
        if "gross" in text
        else "revenue"
    )
    if margin and metric == "revenue":
        raise PlanningFailure("needs_clarification", "Specify operating, net, or gross margin.")
    if metric == "revenue" and not re.search(r"\b(?:revenue|sales)\b", text):
        raise PlanningFailure(
            "needs_clarification", "Specify the income-statement figure to calculate."
        )
    if not margin and metric_families and re.search(r"\b(?:revenue|sales)\b", text):
        raise PlanningFailure(
            "unsupported_question", "Ask about one monetary figure at a time, or specify a margin."
        )
    relative_margin_change = (
        margin
        and bool(re.search(r"\b(?:relative|growth)\b|\bpercent(?:age)? change\b", text))
        and "point" not in text
    )
    steps = []
    outputs = []
    for year in years:
        fact = _select(facts, metric, year)
        operands = [Operand(kind="fact", ref=fact.fact_id)]
        if margin:
            revenue = _select(facts, "revenue", year)
            operands.append(Operand(kind="fact", ref=revenue.fact_id))
        step_id = f"value_{year}"
        label = (
            f"FY{year} {metric.replace('_income', '').replace('_profit', '').replace('_', ' ')} margin"
            if margin
            else f"FY{year} {metric.replace('_', ' ')}"
        )
        steps.append(
            Step(
                step_id=step_id,
                operation="ratio_percent" if margin else "identity",
                operands=tuple(operands),
                label=label,
            )
        )
        outputs.append(step_id)
    if len(years) == 2:
        if relative_margin_change:
            operation = "percent_change"
            label = f"Relative margin change FY{years[1]} to FY{years[0]}"
        elif margin:
            operation = "percentage_point_change"
            label = f"Margin change FY{years[1]} to FY{years[0]}"
        elif "percent" in text or "growth" in text:
            operation = "percent_change"
            label = f"Percentage change FY{years[1]} to FY{years[0]}"
        else:
            operation = "subtract"
            label = f"Change FY{years[1]} to FY{years[0]}"
        steps.append(
            Step(
                step_id="change",
                operation=operation,
                label=label,
                operands=tuple(Operand(kind="step", ref=f"value_{y}") for y in years),
            )
        )
        outputs.append("change")
    return Plan(
        steps=tuple(steps),
        output_steps=tuple(outputs),
        explanation="Annual consolidated figures from the selected report. Changes run from the earlier year to the later year; margin changes use percentage points unless a relative percentage change is requested.",
    )
