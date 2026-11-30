/**
 * LANTERN API Client — Typed wrappers around FastAPI endpoints.
 */

export class ApiError extends Error {
  constructor(message, status, detail = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });

  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }

  if (!response.ok) {
    const msg =
      (data && (data.detail || data.message)) ||
      `Request failed with status ${response.status}`;
    throw new ApiError(msg, response.status, data);
  }
  return data;
}

export function fetchStatus() {
  return requestJson("/api/status");
}

export function createNewGame(sessionId) {
  return requestJson("/api/new", {
    method: "POST",
    body: JSON.stringify({ session_id: sessionId }),
  });
}

export function sendTurn(sessionId, input) {
  return requestJson("/api/turn", {
    method: "POST",
    body: JSON.stringify({ session_id: sessionId, input }),
  });
}

export function fetchSessionDetails(sessionId) {
  return requestJson(`/api/sessions/${encodeURIComponent(sessionId)}`);
}

export function fetchTraces(sessionId, limit = 20) {
  return requestJson(`/api/sessions/${encodeURIComponent(sessionId)}/traces?limit=${limit}`);
}

export function listSaves() {
  return requestJson("/api/saves");
}

export function saveGame(sessionId, slotName, narrativeHistory) {
  return requestJson("/api/saves", {
    method: "POST",
    body: JSON.stringify({
      session_id: sessionId,
      slot_name: slotName,
      narrative_history: narrativeHistory,
    }),
  });
}

export function loadGame(slotName, sessionId) {
  return requestJson("/api/loads", {
    method: "POST",
    body: JSON.stringify({
      slot_name: slotName,
      session_id: sessionId,
    }),
  });
}

export function deleteSave(slotName) {
  return requestJson(`/api/saves/${encodeURIComponent(slotName)}`, {
    method: "DELETE",
  });
}
