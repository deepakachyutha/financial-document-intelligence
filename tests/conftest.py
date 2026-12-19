from decimal import Decimal

import pytest

from finintel.domain import Corpus, Evidence, Fact, Location, Source


@pytest.fixture
def corpus():
    source = Source(
        document_id="acme",
        title="Acme annual report",
        company="Acme",
        report_year=2023,
        sha256="a" * 64,
        source_type="pdf",
        page_count=2,
        parser_version="fixture",
    )
    evidence = []
    facts = []
    for metric, values in (
        ("Total revenue", (200, 100)),
        ("Operating income", (30, 20)),
        ("Net income", (12, 8)),
        ("Gross margin", (90, 50)),
    ):
        eid = metric.lower().replace(" ", "_")
        evidence.append(
            Evidence(
                evidence_id=eid,
                document_id="acme",
                kind="table_row",
                text=f"{metric}: 2023 = {values[0]}; 2022 = {values[1]}",
                heading="INCOME STATEMENTS",
                cells=(metric, str(values[0]), str(values[1])),
                headers=("Metric", "2023", "2022"),
                location=Location(pdf_page=2, printed_page="1", bbox=(10, 20, 300, 40)),
            )
        )
        for year, value in zip((2023, 2022), values, strict=True):
            facts.append(
                Fact(
                    fact_id=f"{eid}_{year}",
                    evidence_id=eid,
                    metric=metric,
                    raw=str(value),
                    value=Decimal(value),
                    year=year,
                    unit="money",
                    currency="USD",
                    scale=Decimal(1000000),
                    scope="consolidated_income_statement",
                )
            )
    return Corpus(sources=(source,), evidence=tuple(evidence), facts=tuple(facts))
