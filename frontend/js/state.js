/**
 * Centralized frontend store synchronized with authoritative SQLite backend state.
 */

const SESSION_STORAGE_KEY = "lantern_active_session_id";
const HISTORY_STORAGE_PREFIX = "lantern_history_";

export function createStore() {
  return {
    sessionId: loadSavedSessionId(),
    runtimeStatus: null,
    sessionDetails: null,
    narrativeHistory: [],
    traces: [],
    selectedTraceIndex: 0,
    isSubmitting: false,
    consoleOpen: false,
    previousHealth: null,
    previousCoins: null,
  };
}

export function generateSessionId() {
  const rand = Math.random().toString(36).slice(2, 8);
  return `s_${Date.now().toString(36)}_${rand}`;
}

export function loadSavedSessionId() {
  try {
    return window.localStorage.getItem(SESSION_STORAGE_KEY) || null;
  } catch {
    return null;
  }
}

export function persistSessionId(sessionId) {
  try {
    window.localStorage.setItem(SESSION_STORAGE_KEY, sessionId);
  } catch {
    // ignore storage restriction
  }
}

export function loadCachedHistory(sessionId) {
  try {
    const raw = window.localStorage.getItem(`${HISTORY_STORAGE_PREFIX}${sessionId}`);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

export function persistCachedHistory(sessionId, history) {
  try {
    window.localStorage.setItem(
      `${HISTORY_STORAGE_PREFIX}${sessionId}`,
      JSON.stringify(history.slice(-120))
    );
  } catch {
    // ignore storage restriction
  }
}
