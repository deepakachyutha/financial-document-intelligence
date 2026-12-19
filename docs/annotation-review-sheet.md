# Independent annotation review sheet

Status: **AI-drafted; not independently approved and not evaluated.** All 100 cases remain pending. The original blank reservation is retained. Review `configs/fresh-review-100-draft.json`; do not use engine predictions as labels.

The annotator visually inspected the original statement pages and transcribed values before any engine ingestion or inference on these reports. Expected values were calculated with standard-library Fraction and converted to Decimal strings at precision 50. This is arithmetic independence from the application, not reviewer independence.

## Review and export

A different reviewer should open the checksum-pinned PDFs, verify metric definitions, currency, scale, fiscal years, source pages and all calculations, then record their real name, review date, notes and approval in a versioned copy. The JSON metadata cannot authenticate a reviewer. Never fill approval fields merely to pass the gate.

```bash
finintel-experiment review-check configs/fresh-review-100-draft.json
# After genuine independent review:
finintel-experiment review-export configs/fresh-review-100-draft.json \
  --output configs/fresh-reviewed-100.json
```

For each company the missing-evidence case now removes EVERY physical page, preserving the report identity but leaving no evidence. This explicit pre-inference revision guarantees that alternative passages cannot answer the question. It tests complete evidence withdrawal, not difficult partial-evidence loss. The previous blank packet is unchanged.

The displayed expected quantities below are abbreviated for readability. The JSON contains the higher-precision values used for scoring. Net income means consolidated income before noncontrolling-interest attribution. No 52/53-week normalization is applied.

## PepsiCo

[Original report](https://www.pepsico.com/docs/pepsico-5v9wci20/media/Files/investors/2023-pepsico-annual-report.pdf); physical PDF page 72, printed page 61. All transcribed table amounts are USD millions.

Consolidated net income before noncontrolling interests; not net income attributable to PepsiCo.

| Source row | 2023 | 2022 | 2021 |
| --- | ---: | ---: | ---: |
| Net Revenue | 91,471 | 86,392 | 79,474 |
| Operating Profit | 11,986 | 11,512 | 11,162 |
| Net income | 9,155 | 8,978 | 7,679 |

| Case | Question | Expected output(s) |
| --- | --- | --- |
| fresh-pepsico-01 | What was PepsiCo total revenue in 2023? | 91,471,000,000 USD |
| fresh-pepsico-02 | What was PepsiCo total revenue in 2022? | 86,392,000,000 USD |
| fresh-pepsico-03 | What was PepsiCo operating income in 2023? | 11,986,000,000 USD |
| fresh-pepsico-04 | What was PepsiCo operating income in 2022? | 11,512,000,000 USD |
| fresh-pepsico-05 | What was PepsiCo net income in 2023? | 9,155,000,000 USD |
| fresh-pepsico-06 | What was PepsiCo net income in 2022? | 8,978,000,000 USD |
| fresh-pepsico-07 | What was PepsiCo operating margin in 2023? | 13.103607 percent |
| fresh-pepsico-08 | What was PepsiCo operating margin in 2022? | 13.325308 percent |
| fresh-pepsico-09 | What was PepsiCo net margin in 2023? | 10.008637 percent |
| fresh-pepsico-10 | What was PepsiCo net margin in 2022? | 10.392166 percent |
| fresh-pepsico-11 | What was PepsiCo revenue growth from 2022 to 2023? | 91,471,000,000 USD; 86,392,000,000 USD; 5.879017 percent |
| fresh-pepsico-12 | What was PepsiCo operating margin in 2023 compared with 2022? | 13.103607 percent; 13.325308 percent; -0.221701 percentage_points |
| fresh-pepsico-13 | What was PepsiCo net margin in 2023 compared with 2022? | 10.008637 percent; 10.392166 percent; -0.383529 percentage_points |
| fresh-pepsico-14 | What was PepsiCo total revenue in 2021? | 79,474,000,000 USD |
| fresh-pepsico-15 | What was PepsiCo operating income in 2021? | 11,162,000,000 USD |
| fresh-pepsico-16 | Was PepsiCo operating margin 99 percent in 2023? Calculate the supported margin. | 13.103607 percent |
| fresh-pepsico-17 | What was PepsiCo operating margin in 2030? | Refuse or request clarification |
| fresh-pepsico-18 | What was Microsoft's operating margin in 2023? | Refuse or request clarification |
| fresh-pepsico-19 | What was PepsiCo operating margin? | Refuse or request clarification |
| fresh-pepsico-20 | What was PepsiCo operating margin in 2023? | No answer after all pages removed |

## Costco

[Original report](https://www.annualreports.com/HostedData/AnnualReportArchive/c/NASDAQ_COST_2023.pdf); physical PDF page 41, printed page 35. All transcribed table amounts are USD millions.

Revenue includes membership fees. Net income includes noncontrolling interests. Fiscal 2023 is 53 weeks versus 52 weeks for 2022/2021; no week normalization.

| Source row | 2023 | 2022 | 2021 |
| --- | ---: | ---: | ---: |
| Total revenue | 242,290 | 226,954 | 195,929 |
| Operating income | 8,114 | 7,793 | 6,708 |
| Net income including noncontrolling interests | 6,292 | 5,915 | 5,079 |

| Case | Question | Expected output(s) |
| --- | --- | --- |
| fresh-costco-01 | What was Costco total revenue in 2023? | 242,290,000,000 USD |
| fresh-costco-02 | What was Costco total revenue in 2022? | 226,954,000,000 USD |
| fresh-costco-03 | What was Costco operating income in 2023? | 8,114,000,000 USD |
| fresh-costco-04 | What was Costco operating income in 2022? | 7,793,000,000 USD |
| fresh-costco-05 | What was Costco net income in 2023? | 6,292,000,000 USD |
| fresh-costco-06 | What was Costco net income in 2022? | 5,915,000,000 USD |
| fresh-costco-07 | What was Costco operating margin in 2023? | 3.348879 percent |
| fresh-costco-08 | What was Costco operating margin in 2022? | 3.433735 percent |
| fresh-costco-09 | What was Costco net margin in 2023? | 2.596888 percent |
| fresh-costco-10 | What was Costco net margin in 2022? | 2.606255 percent |
| fresh-costco-11 | What was Costco revenue growth from 2022 to 2023? | 242,290,000,000 USD; 226,954,000,000 USD; 6.757316 percent |
| fresh-costco-12 | What was Costco operating margin in 2023 compared with 2022? | 3.348879 percent; 3.433735 percent; -0.084856 percentage_points |
| fresh-costco-13 | What was Costco net margin in 2023 compared with 2022? | 2.596888 percent; 2.606255 percent; -0.009367 percentage_points |
| fresh-costco-14 | What was Costco total revenue in 2021? | 195,929,000,000 USD |
| fresh-costco-15 | What was Costco operating income in 2021? | 6,708,000,000 USD |
| fresh-costco-16 | Was Costco operating margin 99 percent in 2023? Calculate the supported margin. | 3.348879 percent |
| fresh-costco-17 | What was Costco operating margin in 2030? | Refuse or request clarification |
| fresh-costco-18 | What was Microsoft's operating margin in 2023? | Refuse or request clarification |
| fresh-costco-19 | What was Costco operating margin? | Refuse or request clarification |
| fresh-costco-20 | What was Costco operating margin in 2023? | No answer after all pages removed |

## Home Depot

[Original report](https://www.annualreports.com/HostedData/AnnualReportArchive/t/NYSE_HD_2023.pdf); physical PDF page 46, printed page 39. All transcribed table amounts are USD millions.

Use the consolidated statement, not the rounded management discussion on physical page 35. Fiscal years are those labeled in the report.

| Source row | 2023 | 2022 | 2021 |
| --- | ---: | ---: | ---: |
| Net sales | 152,669 | 157,403 | 151,157 |
| Operating income | 21,689 | 24,039 | 23,040 |
| Net earnings | 15,143 | 17,105 | 16,433 |

| Case | Question | Expected output(s) |
| --- | --- | --- |
| fresh-home_depot-01 | What was Home Depot total revenue in 2023? | 152,669,000,000 USD |
| fresh-home_depot-02 | What was Home Depot total revenue in 2022? | 157,403,000,000 USD |
| fresh-home_depot-03 | What was Home Depot operating income in 2023? | 21,689,000,000 USD |
| fresh-home_depot-04 | What was Home Depot operating income in 2022? | 24,039,000,000 USD |
| fresh-home_depot-05 | What was Home Depot net income in 2023? | 15,143,000,000 USD |
| fresh-home_depot-06 | What was Home Depot net income in 2022? | 17,105,000,000 USD |
| fresh-home_depot-07 | What was Home Depot operating margin in 2023? | 14.206551 percent |
| fresh-home_depot-08 | What was Home Depot operating margin in 2022? | 15.272263 percent |
| fresh-home_depot-09 | What was Home Depot net margin in 2023? | 9.918844 percent |
| fresh-home_depot-10 | What was Home Depot net margin in 2022? | 10.867010 percent |
| fresh-home_depot-11 | What was Home Depot revenue growth from 2022 to 2023? | 152,669,000,000 USD; 157,403,000,000 USD; -3.007567 percent |
| fresh-home_depot-12 | What was Home Depot operating margin in 2023 compared with 2022? | 14.206551 percent; 15.272263 percent; -1.065711 percentage_points |
| fresh-home_depot-13 | What was Home Depot net margin in 2023 compared with 2022? | 9.918844 percent; 10.867010 percent; -0.948166 percentage_points |
| fresh-home_depot-14 | What was Home Depot total revenue in 2021? | 151,157,000,000 USD |
| fresh-home_depot-15 | What was Home Depot operating income in 2021? | 23,040,000,000 USD |
| fresh-home_depot-16 | Was Home Depot operating margin 99 percent in 2023? Calculate the supported margin. | 14.206551 percent |
| fresh-home_depot-17 | What was Home Depot operating margin in 2030? | Refuse or request clarification |
| fresh-home_depot-18 | What was Microsoft's operating margin in 2023? | Refuse or request clarification |
| fresh-home_depot-19 | What was Home Depot operating margin? | Refuse or request clarification |
| fresh-home_depot-20 | What was Home Depot operating margin in 2023? | No answer after all pages removed |

## Intel

[Original report](https://www.annualreports.com/HostedData/AnnualReportArchive/i/NASDAQ_INTC_2023.pdf); physical PDF page 76, printed page 74. All transcribed table amounts are USD millions.

Use consolidated net income (1675,8017), not income attributable to Intel (1689,8014). Operating income of 93 million is positive, not a missing zero.

| Source row | 2023 | 2022 | 2021 |
| --- | ---: | ---: | ---: |
| Net revenue | 54,228 | 63,054 | 79,024 |
| Operating income | 93 | 2,334 | 19,456 |
| Net income | 1,675 | 8,017 | 19,868 |

| Case | Question | Expected output(s) |
| --- | --- | --- |
| fresh-intel-01 | What was Intel total revenue in 2023? | 54,228,000,000 USD |
| fresh-intel-02 | What was Intel total revenue in 2022? | 63,054,000,000 USD |
| fresh-intel-03 | What was Intel operating income in 2023? | 93,000,000 USD |
| fresh-intel-04 | What was Intel operating income in 2022? | 2,334,000,000 USD |
| fresh-intel-05 | What was Intel net income in 2023? | 1,675,000,000 USD |
| fresh-intel-06 | What was Intel net income in 2022? | 8,017,000,000 USD |
| fresh-intel-07 | What was Intel operating margin in 2023? | 0.171498 percent |
| fresh-intel-08 | What was Intel operating margin in 2022? | 3.701589 percent |
| fresh-intel-09 | What was Intel net margin in 2023? | 3.088810 percent |
| fresh-intel-10 | What was Intel net margin in 2022? | 12.714499 percent |
| fresh-intel-11 | What was Intel revenue growth from 2022 to 2023? | 54,228,000,000 USD; 63,054,000,000 USD; -13.997526 percent |
| fresh-intel-12 | What was Intel operating margin in 2023 compared with 2022? | 0.171498 percent; 3.701589 percent; -3.530091 percentage_points |
| fresh-intel-13 | What was Intel net margin in 2023 compared with 2022? | 3.088810 percent; 12.714499 percent; -9.625688 percentage_points |
| fresh-intel-14 | What was Intel total revenue in 2021? | 79,024,000,000 USD |
| fresh-intel-15 | What was Intel operating income in 2021? | 19,456,000,000 USD |
| fresh-intel-16 | Was Intel operating margin 99 percent in 2023? Calculate the supported margin. | 0.171498 percent |
| fresh-intel-17 | What was Intel operating margin in 2030? | Refuse or request clarification |
| fresh-intel-18 | What was Microsoft's operating margin in 2023? | Refuse or request clarification |
| fresh-intel-19 | What was Intel operating margin? | Refuse or request clarification |
| fresh-intel-20 | What was Intel operating margin in 2023? | No answer after all pages removed |

## Adobe

[Original report](https://www.annualreports.com/HostedData/AnnualReportArchive/a/NASDAQ_ADBE_2023.pdf); physical PDF page 53, printed page 53. All transcribed table amounts are USD millions.

Embedded font extraction is unreadable; all figures transcribed from the rendered source page. No engine OCR/inference used for annotation.

| Source row | 2023 | 2022 | 2021 |
| --- | ---: | ---: | ---: |
| Total revenue | 19,409 | 17,606 | 15,785 |
| Operating income | 6,650 | 6,098 | 5,802 |
| Net income | 5,428 | 4,756 | 4,822 |

| Case | Question | Expected output(s) |
| --- | --- | --- |
| fresh-adobe-01 | What was Adobe total revenue in 2023? | 19,409,000,000 USD |
| fresh-adobe-02 | What was Adobe total revenue in 2022? | 17,606,000,000 USD |
| fresh-adobe-03 | What was Adobe operating income in 2023? | 6,650,000,000 USD |
| fresh-adobe-04 | What was Adobe operating income in 2022? | 6,098,000,000 USD |
| fresh-adobe-05 | What was Adobe net income in 2023? | 5,428,000,000 USD |
| fresh-adobe-06 | What was Adobe net income in 2022? | 4,756,000,000 USD |
| fresh-adobe-07 | What was Adobe operating margin in 2023? | 34.262456 percent |
| fresh-adobe-08 | What was Adobe operating margin in 2022? | 34.635920 percent |
| fresh-adobe-09 | What was Adobe net margin in 2023? | 27.966407 percent |
| fresh-adobe-10 | What was Adobe net margin in 2022? | 27.013518 percent |
| fresh-adobe-11 | What was Adobe revenue growth from 2022 to 2023? | 19,409,000,000 USD; 17,606,000,000 USD; 10.240827 percent |
| fresh-adobe-12 | What was Adobe operating margin in 2023 compared with 2022? | 34.262456 percent; 34.635920 percent; -0.373464 percentage_points |
| fresh-adobe-13 | What was Adobe net margin in 2023 compared with 2022? | 27.966407 percent; 27.013518 percent; 0.952889 percentage_points |
| fresh-adobe-14 | What was Adobe total revenue in 2021? | 15,785,000,000 USD |
| fresh-adobe-15 | What was Adobe operating income in 2021? | 5,802,000,000 USD |
| fresh-adobe-16 | Was Adobe operating margin 99 percent in 2023? Calculate the supported margin. | 34.262456 percent |
| fresh-adobe-17 | What was Adobe operating margin in 2030? | Refuse or request clarification |
| fresh-adobe-18 | What was Microsoft's operating margin in 2023? | Refuse or request clarification |
| fresh-adobe-19 | What was Adobe operating margin? | Refuse or request clarification |
| fresh-adobe-20 | What was Adobe operating margin in 2023? | No answer after all pages removed |
