/**
 * LANTERN Main Frontend Controller — Event wiring, session lifecycle, and UI state transitions.
 */

import {
  ApiError,
  createNewGame,
  deleteSave,
  fetchSessionDetails,
  fetchStatus,
  fetchTraces,
  listSaves,
  loadGame,
  saveGame,
  sendTurn,
} from "./api.js";
import { renderDeveloperConsole } from "./debug.js";
import {
  createStore,
  generateSessionId,
  loadCachedHistory,
  persistCachedHistory,
  persistSessionId,
} from "./state.js";
import {
  formatTime,
  renderExampleChips,
  renderHeader,
  renderSaveSlotsModal,
  renderSidebar,
  renderStoryFeed,
  setModelStatusError,
  showToast,
} from "./ui.js";

const store = createStore();

const composerForm = document.getElementById("composer-form");
const commandInput = document.getElementById("command-input");
const submitBtn = document.getElementById("submit-btn");
const composerError = document.getElementById("composer-error");

function openModal(modalId) {
  const modal = document.getElementById(modalId);
  modal.classList.remove("hidden");
}

function closeModal(modalId) {
  document.getElementById(modalId).classList.add("hidden");
  commandInput.focus();
}

function closeAllModals() {
  for (const id of ["modal-save", "modal-load", "modal-help"]) {
    document.getElementById(id).classList.add("hidden");
  }
}

function setSubmitting(busy) {
  store.isSubmitting = busy;
  const terminal = store.sessionDetails && store.sessionDetails.state.status !== "playing";
  commandInput.disabled = busy || Boolean(terminal);
  submitBtn.disabled = busy || Boolean(terminal);
  submitBtn.textContent = busy ? "…" : "Act";
}

function renderAll() {
  renderHeader(store.runtimeStatus, store.sessionDetails);
  renderSidebar(
    store.sessionDetails,
    store.previousHealth,
    store.previousCoins,
    (prefill) => {
      if (store.isSubmitting) return;
      commandInput.value = prefill;
      commandInput.focus();
    }
  );
  if (store.sessionDetails) {
    store.previousHealth = store.sessionDetails.state.health;
    store.previousCoins = store.sessionDetails.state.coins;
  }
  renderExampleChips(store.sessionDetails, (cmd) => submitCommand(cmd));
  renderStoryFeed(store.narrativeHistory, store.sessionDetails, {
    isWaiting: store.isSubmitting,
    onRetryLast: (cmd) => submitCommand(cmd),
    onNewGame: () => startNewAdventure(),
    onOpenLoad: () => openLoadModal(),
  });
  renderDeveloperConsole(store.traces, store.selectedTraceIndex, store.sessionId);
  setSubmitting(store.isSubmitting);
}

async function startNewAdventure() {
  if (store.isSubmitting) return;
  try {
    composerError.textContent = "";
    const newId = generateSessionId();
    store.sessionId = newId;
    persistSessionId(newId);
    store.previousHealth = null;
    store.previousCoins = null;

    await createNewGame(newId);
    const details = await fetchSessionDetails(newId);
    store.sessionDetails = details;
    store.traces = details.traces || [];
    store.selectedTraceIndex = 0;
    store.narrativeHistory = [
      {
        kind: "narrator",
        isOpening: true,
        text: details.world_meta.intro_narration,
        actions: [],
        needsClarification: false,
        time: formatTime(),
      },
    ];
    persistCachedHistory(newId, store.narrativeHistory);
    renderAll();
    commandInput.focus();
    showToast("New adventure started.", "success");
  } catch (err) {
    showToast(err.message || "Failed to start new adventure.", "error");
  }
}

async function refreshSessionAndTraces(sessionId) {
  const details = await fetchSessionDetails(sessionId);
  store.sessionDetails = details;
  store.traces = details.traces || (await fetchTraces(sessionId)).traces || [];
  store.selectedTraceIndex = 0;
}

async function submitCommand(rawText) {
  if (store.isSubmitting) return;
  const trimmed = rawText.trim();
  composerError.textContent = "";

  if (!trimmed) {
    composerError.textContent = "Enter an action command first.";
    commandInput.focus();
    return;
  }
  if (trimmed.length > 500) {
    composerError.textContent = "Command must be 500 characters or fewer.";
    commandInput.focus();
    return;
  }

  store.narrativeHistory.push({
    kind: "player",
    text: trimmed,
    time: formatTime(),
  });
  commandInput.value = "";
  setSubmitting(true);
  renderAll();

  try {
    const turnRes = await sendTurn(store.sessionId, trimmed);
    store.narrativeHistory.push({
      kind: "narrator",
      text: turnRes.narration,
      actions: turnRes.actions || [],
      needsClarification: Boolean(turnRes.needs_clarification),
      time: formatTime(),
    });
    persistCachedHistory(store.sessionId, store.narrativeHistory);
    await refreshSessionAndTraces(store.sessionId);
    if (store.runtimeStatus) {
      renderHeader(store.runtimeStatus, store.sessionDetails);
    }
  } catch (err) {
    let message = "Unable to process command right now.";
    if (err instanceof ApiError) {
      if (err.status === 503) {
        setModelStatusError("Model Timed Out / Unavailable");
        message = `${err.message} State remains safely unchanged.`;
      } else {
        message = err.message;
      }
    }
    store.narrativeHistory.push({
      kind: "error",
      text: message,
      retryCommand: trimmed,
      time: formatTime(),
    });
    try {
      await refreshSessionAndTraces(store.sessionId);
    } catch {
      // keep existing details if unreachable
    }
    showToast(message, "error");
  } finally {
    setSubmitting(false);
    renderAll();
    if (!commandInput.disabled) {
      commandInput.focus();
    }
  }
}

async function openLoadModal() {
  openModal("modal-load");
  try {
    const data = await listSaves();
    renderSaveSlotsModal(data.saves, {
      onLoadSlot: async (slotName) => {
        try {
          const targetId = store.sessionId || generateSessionId();
          const res = await loadGame(slotName, targetId);
          store.sessionId = res.session_id;
          persistSessionId(res.session_id);
          store.previousHealth = null;
          store.previousCoins = null;
          store.narrativeHistory =
            Array.isArray(res.narrative_history) && res.narrative_history.length
              ? res.narrative_history
              : [{ kind: "narrator", isOpening: true, text: "Chapter restored.", actions: [] }];
          persistCachedHistory(res.session_id, store.narrativeHistory);
          await refreshSessionAndTraces(res.session_id);
          closeModal("modal-load");
          renderAll();
          showToast(`Loaded '${slotName}'.`, "success");
        } catch (err) {
          showToast(err.message || "Failed to load save slot.", "error");
        }
      },
      onDeleteSlot: async (slotName) => {
        try {
          await deleteSave(slotName);
          showToast(`Deleted '${slotName}'.`, "info");
          await openLoadModal();
        } catch (err) {
          showToast(err.message || "Failed to delete save.", "error");
        }
      },
    });
  } catch (err) {
    showToast(err.message || "Could not load saved chapters.", "error");
  }
}

function toggleConsole(forceState = null) {
  store.consoleOpen = forceState !== null ? forceState : !store.consoleOpen;
  const drawer = document.getElementById("dev-console");
  const btn = document.getElementById("btn-toggle-console");
  drawer.classList.toggle("hidden", !store.consoleOpen);
  btn.setAttribute("aria-expanded", String(store.consoleOpen));
  btn.classList.toggle("btn-active", store.consoleOpen);
  if (store.consoleOpen) {
    renderDeveloperConsole(store.traces, store.selectedTraceIndex, store.sessionId);
  }
}

async function bootstrap() {
  try {
    store.runtimeStatus = await fetchStatus();
  } catch {
    showToast("Server status unavailable.", "error");
  }

  if (store.sessionId) {
    try {
      const details = await fetchSessionDetails(store.sessionId);
      store.sessionDetails = details;
      store.traces = details.traces || [];
      const cached = loadCachedHistory(store.sessionId);
      store.narrativeHistory = cached.length
        ? cached
        : [
            {
              kind: "narrator",
              isOpening: true,
              text: details.last_narration || details.world_meta.intro_narration,
              actions: [],
              needsClarification: false,
            },
          ];
      renderAll();
      commandInput.focus();
      return;
    } catch {
      // Session missing in DB after clean DB reset -> create fresh session
    }
  }

  await startNewAdventure();
}

// Event Listeners
composerForm.addEventListener("submit", (e) => {
  e.preventDefault();
  submitCommand(commandInput.value);
});

commandInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    submitCommand(commandInput.value);
  }
});

document.getElementById("btn-new-game").addEventListener("click", startNewAdventure);

document.getElementById("btn-save-game").addEventListener("click", () => {
  const input = document.getElementById("save-slot-input");
  const roomId = store.sessionDetails ? store.sessionDetails.room_info.id : "chapter";
  input.value = `${roomId}_turn_${store.sessionDetails ? store.sessionDetails.turn_count : 0}`;
  openModal("modal-save");
  input.focus();
  input.select();
});

document.getElementById("save-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const slotInput = document.getElementById("save-slot-input");
  const slotName = slotInput.value.trim();
  if (!slotName) return;
  try {
    await saveGame(store.sessionId, slotName, store.narrativeHistory);
    closeModal("modal-save");
    showToast(`Saved progress to '${slotName}'.`, "success");
  } catch (err) {
    showToast(err.message || "Failed to save game.", "error");
  }
});

document.getElementById("btn-load-game").addEventListener("click", openLoadModal);
document.getElementById("btn-toggle-console").addEventListener("click", () => toggleConsole());
document.getElementById("btn-close-console").addEventListener("click", () => toggleConsole(false));
document.getElementById("btn-help").addEventListener("click", () => openModal("modal-help"));

document.getElementById("dbg-turn-select").addEventListener("change", (e) => {
  store.selectedTraceIndex = Number(e.target.value) || 0;
  renderDeveloperConsole(store.traces, store.selectedTraceIndex, store.sessionId);
});

document.querySelectorAll("[data-close-modal]").forEach((btn) => {
  btn.addEventListener("click", () => closeModal(btn.getAttribute("data-close-modal")));
});

document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
  backdrop.addEventListener("click", (e) => {
    if (e.target === backdrop) closeAllModals();
  });
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    closeAllModals();
  } else if (e.altKey && e.key.toLowerCase() === "d") {
    e.preventDefault();
    toggleConsole();
  } else if (
    e.key === "?" &&
    document.activeElement !== commandInput &&
    document.activeElement.tagName !== "INPUT"
  ) {
    e.preventDefault();
    openModal("modal-help");
  }
});

bootstrap();
