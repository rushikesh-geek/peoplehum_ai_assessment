/**
 * Developer Console Drawer — Displays genuine backend traces without fabricated data.
 */

export function renderDeveloperConsole(traces, selectedIndex = 0, activeSessionId = null) {
  const selectEl = document.getElementById("dbg-turn-select");
  selectEl.replaceChildren();

  if (!traces || !traces.length) {
    const opt = document.createElement("option");
    opt.value = "0";
    opt.textContent = "No turns recorded yet";
    selectEl.appendChild(opt);
    clearConsoleFields(activeSessionId);
    return;
  }

  traces.forEach((tr, idx) => {
    const opt = document.createElement("option");
    opt.value = String(idx);
    const label = tr.error_category
      ? `Turn ${tr.turn_number} [${tr.error_category}]`
      : `Turn ${tr.turn_number} (${tr.total_latency_ms}ms)`;
    opt.textContent = label;
    if (idx === selectedIndex) opt.selected = true;
    selectEl.appendChild(opt);
  });

  const trace = traces[Math.min(selectedIndex, traces.length - 1)];
  document.getElementById("dbg-session-id").textContent = trace.session_id || "—";
  document.getElementById("dbg-turn-id").textContent = `${trace.turn_id} (#${trace.turn_number})`;
  document.getElementById("dbg-model-id").textContent = `${trace.model_id} [${trace.pipeline_mode}]`;
  document.getElementById("dbg-lat-parser").textContent = `${trace.parser_latency_ms}ms`;
  document.getElementById("dbg-lat-engine").textContent = `${trace.engine_latency_ms}ms`;
  document.getElementById("dbg-lat-narrator").textContent = `${trace.narrator_latency_ms}ms`;
  document.getElementById("dbg-lat-total").textContent = `${trace.total_latency_ms}ms`;

  document.getElementById("dbg-player-input").textContent = trace.player_input || "—";
  document.getElementById("dbg-request-meta").textContent = JSON.stringify(
    {
      parser_request: trace.model_request_meta,
      narrator: trace.narrator_meta,
      error_category: trace.error_category,
      error_detail: trace.error_detail,
    },
    null,
    2
  );

  let rawDisplay = trace.raw_model_response || "—";
  if (trace.thinking_text) {
    rawDisplay = `[Extracted <think>]\n${trace.thinking_text}\n\n[Output]\n${rawDisplay}`;
  }
  document.getElementById("dbg-raw-response").textContent = rawDisplay;

  document.getElementById("dbg-schema-validation").textContent = JSON.stringify(
    {
      ...trace.schema_validation,
      needs_clarification: trace.needs_clarification,
      clarification_question: trace.clarification_question,
    },
    null,
    2
  );
  document.getElementById("dbg-parsed-actions").textContent = JSON.stringify(
    trace.parsed_actions || [],
    null,
    2
  );
  document.getElementById("dbg-engine-decisions").textContent = JSON.stringify(
    {
      decisions: trace.rule_engine_decisions || [],
      rejection_reasons: trace.rejection_reasons || [],
      state_transition_summary: trace.state_transition_summary || {},
    },
    null,
    2
  );
  document.getElementById("dbg-state-before").textContent = JSON.stringify(
    trace.state_before || {},
    null,
    2
  );
  document.getElementById("dbg-state-after").textContent = JSON.stringify(
    trace.state_after || {},
    null,
    2
  );
}

function clearConsoleFields(activeSessionId = null) {
  document.getElementById("dbg-session-id").textContent = activeSessionId || "—";
  for (const id of [
    "dbg-turn-id",
    "dbg-model-id",
    "dbg-player-input",
    "dbg-raw-response",
  ]) {
    document.getElementById(id).textContent = "—";
  }
  document.getElementById("dbg-lat-parser").textContent = "0ms";
  document.getElementById("dbg-lat-engine").textContent = "0ms";
  document.getElementById("dbg-lat-narrator").textContent = "0ms";
  document.getElementById("dbg-lat-total").textContent = "0ms";
  document.getElementById("dbg-request-meta").textContent = "{}";
  document.getElementById("dbg-schema-validation").textContent = "{}";
  document.getElementById("dbg-parsed-actions").textContent = "[]";
  document.getElementById("dbg-engine-decisions").textContent = "[]";
  document.getElementById("dbg-state-before").textContent = "{}";
  document.getElementById("dbg-state-after").textContent = "{}";
}
