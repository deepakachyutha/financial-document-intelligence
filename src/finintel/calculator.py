"""Execute a bounded, unit-checked program. No source strings are executed as code."""

from decimal import Decimal, DecimalException, localcontext

from finintel.domain import Calculation, ComputedValue, Fact, Plan
from finintel.numbers import display_decimal


class CalculationError(ValueError):
    pass


def _compatible(values: list[ComputedValue]) -> None:
    signatures = {(v.unit, v.currency) for v in values}
    if len(signatures) != 1:
        raise CalculationError("The operands have incompatible units or currencies")


def execute(plan: Plan, facts: dict[str, Fact]) -> tuple[Calculation, ...]:
    computed: dict[str, ComputedValue] = {}
    calculations: list[Calculation] = []
    with localcontext() as ctx:
        ctx.prec = 40
        for step in plan.steps:
            if step.step_id in computed:
                raise CalculationError("Step IDs must be unique")
            args: list[ComputedValue] = []
            for operand in step.operands:
                if operand.kind == "fact":
                    if operand.ref not in facts:
                        raise CalculationError(f"Unknown or unselected fact: {operand.ref}")
                    fact = facts[operand.ref]
                    if fact.unit == "unknown":
                        raise CalculationError("An operand has an unresolved unit")
                    args.append(
                        ComputedValue(
                            value=fact.value * fact.scale,
                            unit=fact.unit,
                            currency=fact.currency,
                            fact_ids=(fact.fact_id,),
                        )
                    )
                else:
                    if operand.ref not in computed:
                        raise CalculationError("A step must refer only to earlier steps")
                    args.append(computed[operand.ref])
            operation = step.operation
            if operation == "identity" and len(args) != 1:
                raise CalculationError("Identity requires one operand")
            if operation not in {"identity", "add", "average"} and len(args) != 2:
                raise CalculationError(f"{operation} requires two operands")
            if operation in {"add", "average"} and len(args) < 2:
                raise CalculationError(f"{operation} requires at least two operands")
            value, unit, currency = args[0].value, args[0].unit, args[0].currency
            used_ids = tuple(dict.fromkeys(fid for arg in args for fid in arg.fact_ids))
            scopes = {facts[fid].scope for fid in used_ids}
            if len(scopes) != 1:
                raise CalculationError("Operands mix different financial scopes")
            try:
                if operation in {
                    "add",
                    "subtract",
                    "average",
                    "percent_change",
                    "percentage_point_change",
                }:
                    _compatible(args)
                if operation == "add":
                    value = sum((a.value for a in args), Decimal(0))
                elif operation == "average":
                    value = sum((a.value for a in args), Decimal(0)) / len(args)
                elif operation in {"subtract", "percentage_point_change"}:
                    value = args[0].value - args[1].value
                    if operation == "percentage_point_change":
                        if unit != "percent":
                            raise CalculationError("Percentage-point changes require percentages")
                        unit = "percentage_points"
                elif operation == "multiply":
                    if args[0].unit == "number":
                        unit, currency = args[1].unit, args[1].currency
                    elif args[1].unit != "number":
                        raise CalculationError("Multiplication requires a dimensionless operand")
                    value = args[0].value * args[1].value
                elif operation in {"divide", "ratio_percent", "percent_change"}:
                    if args[1].value == 0:
                        raise CalculationError("Division by zero")
                    if operation == "percent_change":
                        if args[1].value < 0:
                            raise CalculationError(
                                "Percentage change from a negative base needs an explicit convention"
                            )
                        value = (args[0].value - args[1].value) / args[1].value * 100
                        unit, currency = "percent", None
                    else:
                        if operation == "ratio_percent" or args[1].unit != "number":
                            _compatible(args)
                            unit, currency = "number", None
                        value = args[0].value / args[1].value
                        if operation == "ratio_percent":
                            value *= 100
                            unit = "percent"
                if not value.is_finite() or abs(value) > Decimal("1e30"):
                    raise CalculationError(
                        "Result is non-finite or exceeds the supported magnitude"
                    )
            except DecimalException as exc:
                raise CalculationError("Decimal calculation failed") from exc
            result = ComputedValue(value=value, unit=unit, currency=currency, fact_ids=used_ids)
            computed[step.step_id] = result
            numbers = [str(a.value) for a in args]
            if operation == "ratio_percent":
                formula = f"({numbers[0]} / {numbers[1]}) × 100"
            elif operation == "percent_change":
                formula = f"(({numbers[0]} - {numbers[1]}) / {numbers[1]}) × 100"
            elif operation in {"subtract", "percentage_point_change"}:
                formula = f"{numbers[0]} - {numbers[1]}"
            elif operation == "average":
                formula = f"({' + '.join(numbers)}) / {len(numbers)}"
            elif operation == "identity":
                formula = numbers[0]
            else:
                formula = {"add": " + ", "multiply": " × ", "divide": " / "}[operation].join(
                    numbers
                )
            calculations.append(
                Calculation(
                    step_id=step.step_id,
                    label=step.label,
                    operation=operation,
                    formula=formula,
                    display_value=display_decimal(result.value),
                    result=result,
                )
            )
    if any(output not in computed for output in plan.output_steps):
        raise CalculationError("Requested output does not exist")
    return tuple(calculations)
