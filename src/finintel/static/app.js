"use strict";

const byId = (id) => document.getElementById(id);

// Evidence is untrusted text. Never interpolate it into HTML.
function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function requestJson(url, options) {
  const response = await fetch(url, options);
  const body = await response.json();
  if (!response.ok) {
    const message = typeof body.detail === "string"
      ? body.detail
      : "The request could not be processed.";
    throw new Error(message);
  }
  return body;
}

async function loadLibrary() {
  try {
    const [health, library] = await Promise.all([
      requestJson("/health"),
      requestJson("/documents"),
    ]);
    byId("mode").textContent = health.llm_enabled
      ? "LLM planner enabled"
      : "Local evidence demo";
    byId("planner-hint").textContent = health.llm_enabled
      ? "The model selects operands; Python validates and calculates."
      : "No API key needed. Supports annual operating, gross and net margins, revenue, and two-year comparisons.";

    for (const source of library.documents) {
      const option = element("option", `${source.company} · ${source.report_year || "Report"}`);
      option.value = source.document_id;
      byId("document").append(option);
    }
    for (const option of byId("retrieval").options) {
      if (option.value !== "bm25" && !health.dense_enabled) option.disabled = true;
      if (option.value === "hybrid_rerank" && !health.reranker_enabled) option.disabled = true;
    }
    for (const [count, label] of [
      [library.evidence_count, "evidence items"],
      [library.fact_count, "parsed figures"],
    ]) {
      const cell = element("div");
      cell.append(element("strong", count), element("span", label, "hint"));
      byId("library").append(cell);
    }
  } catch (error) {
    byId("mode").textContent = "Setup needed";
    byId("planner-hint").textContent = error.message;
    byId("submit").disabled = true;
  }
}

function renderCalculation(calculation) {
  const card = element("div", undefined, "result");
  const unit = calculation.result.currency || calculation.result.unit.replaceAll("_", " ");
  card.append(
    element("div", calculation.label, "hint"),
    // The server formats Decimal values; browser floating-point arithmetic is unnecessary.
    element("div", `${calculation.display_value} ${unit}`, "value"),
    element("p", calculation.formula, "formula"),
  );
  return card;
}

function renderCitation(citation) {
  const { fact, evidence, source } = citation;
  const card = element("div", undefined, "source");
  card.append(
    element("strong", `${fact.metric} · ${fact.year ?? "period unspecified"}`),
    element("div", `${fact.raw} ${fact.currency || fact.unit} · scale ${fact.scale}`, "hint"),
    element("blockquote", evidence.text),
  );
  if (evidence.extraction?.method === "ocr") {
    card.append(element("p", "Read from the page image; two readings agreed. Check the original page for recognition errors.", "hint"));
  }
  const { pdf_page: page, printed_page: printed } = evidence.location;
  if (page) {
    const label = `Open PDF page ${page}${printed ? " · printed " + printed : ""} ↗`;
    const link = element("a", label);
    link.href = `/documents/${encodeURIComponent(source.document_id)}/pdf#page=${page}`;
    link.target = "_blank";
    link.rel = "noopener";
    card.append(link);
  }
  return card;
}

function renderAnswer(answer) {
  byId("answer").replaceChildren(element("h2", "Answer & calculation"));
  byId("citations").replaceChildren();
  byId("citations").className = "";
  if (answer.status !== "answered") {
    byId("answer").append(element("div", answer.message, "warning"));
    byId("citations").append(element(
      "p",
      "No calculated answer was returned because the necessary interpretation or support was unavailable.",
      "hint",
    ));
  } else {
    for (const calculation of answer.calculations) {
      if (answer.output_steps.includes(calculation.step_id)) {
        byId("answer").append(renderCalculation(calculation));
      }
    }
    for (const citation of answer.citations) {
      byId("citations").append(renderCitation(citation));
    }
  }
  const details = element("details");
  details.append(
    element("summary", "Inspect the evidence and calculation record"),
    element("pre", JSON.stringify(answer, null, 2)),
  );
  byId("answer").append(details);
  const milliseconds = Math.round(answer.timings_ms.total || 0);
  byId("answer").append(element(
    "p", `${answer.planner} · ${milliseconds} ms · ${answer.status.replaceAll("_", " ")}`, "hint",
  ));
}

byId("question-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  byId("submit").disabled = true;
  byId("submit").textContent = "Checking evidence…";
  byId("citations").replaceChildren(element("p", "Checking supporting figures…", "hint"));
  try {
    const answer = await requestJson("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question: byId("question").value,
        document_id: byId("document").value,
        retrieval: byId("retrieval").value,
      }),
    });
    renderAnswer(answer);
  } catch (error) {
    byId("answer").replaceChildren(element("div", error.message, "warning"));
    byId("citations").replaceChildren(element("p", "No evidence returned.", "hint"));
  } finally {
    byId("submit").disabled = false;
    byId("submit").textContent = "Find a supported answer →";
  }
});

byId("example").addEventListener("click", () => {
  const selected = byId("document").selectedOptions[0];
  const company = selected ? selected.textContent.split(" · ")[0] : "Microsoft";
  byId("question").value = `What was ${company} revenue growth from 2022 to 2023?`;
});

loadLibrary();
