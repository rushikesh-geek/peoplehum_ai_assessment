/**
 * XSS-safe DOM rendering for Story Feed, Game-State Sidebar, Modals, and Toasts.
 * Uses textContent exclusively for all player, AI, and world text.
 */

function el(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null) node.textContent = text;
  return node;
}

export function formatTime(isoOrDate = null) {
  const d = isoOrDate ? new Date(isoOrDate) : new Date();
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function showToast(message, variant = "info") {
  const region = document.getElementById("toast-region");
  const toast = el("div", `toast ${variant}`, message);
  region.appendChild(toast);
  window.setTimeout(() => {
    toast.remove();
  }, 3400);
}

export function renderHeader(runtimeStatus, sessionDetails) {
  const fixtureBadge = document.getElementById("fixture-badge");
  const locPill = document.getElementById("header-location");
  const modelDot = document.getElementById("model-status-dot");
  const modelLabel = document.getElementById("model-status-label");
  const worldBanner = document.getElementById("world-title-banner");
  const turnBadge = document.getElementById("session-turn-badge");

  if (runtimeStatus) {
    fixtureBadge.classList.toggle("hidden", !runtimeStatus.is_non_authoritative_fixture);
    modelDot.className = runtimeStatus.mode === "mock" ? "status-dot mock" : "status-dot";
    modelLabel.textContent =
      runtimeStatus.mode === "mock"
        ? "Mock Mode (Deterministic)"
        : `Local LLM: ${runtimeStatus.model}`;
  }

  if (sessionDetails) {
    const room = sessionDetails.room_info;
    const shortChapter = room.chapter ? room.chapter.split("—")[0].trim() : "";
    locPill.textContent = shortChapter ? `${shortChapter} · ${room.name}` : room.name;
    worldBanner.textContent = sessionDetails.world_meta.title;
    turnBadge.textContent = `Session ${sessionDetails.session_id} · Turn ${sessionDetails.turn_count}`;
  }
}

export function setModelStatusError(errorText) {
  const modelDot = document.getElementById("model-status-dot");
  const modelLabel = document.getElementById("model-status-label");
  modelDot.className = "status-dot error";
  modelLabel.textContent = errorText || "Model Unavailable";
}

export function renderSidebar(sessionDetails, prevHealth, prevCoins, onPrefillCommand) {
  if (!sessionDetails) return;
  const { state, room_info: room, inventory_details: invDetails, rules_summary: rules } = sessionDetails;

  document.getElementById("sidebar-room-name").textContent = room.name;
  document.getElementById("sidebar-room-chapter").textContent = room.chapter || "";
  document.getElementById("sidebar-room-desc").textContent = room.description;

  const statusBadge = document.getElementById("sidebar-status-badge");
  statusBadge.textContent = state.status;
  statusBadge.className = `game-status-badge ${state.status}`;

  // Exits
  const exitsWrap = document.getElementById("sidebar-exits");
  exitsWrap.replaceChildren();
  const exitEntries = Object.values(room.exits || {});
  if (exitEntries.length === 0) {
    exitsWrap.appendChild(el("span", "empty-muted", "No visible exits"));
  } else {
    for (const ex of exitEntries) {
      const btn = el("button", "exit-pill");
      btn.type = "button";
      btn.title = `${ex.description || ex.target_room_name}`;
      btn.textContent = ex.locked ? `${ex.direction} (locked)` : ex.direction;
      btn.addEventListener("click", () => onPrefillCommand(`go ${ex.direction}`));
      exitsWrap.appendChild(btn);
    }
  }

  // Health & Coins with delta flash
  const healthEl = document.getElementById("sidebar-health");
  const healthBar = document.getElementById("sidebar-health-bar");
  const healthBox = document.getElementById("vital-health-box");
  healthEl.textContent = `${state.health} / ${rules.max_health}`;
  const pct = Math.max(0, Math.min(100, Math.round((state.health / rules.max_health) * 100)));
  healthBar.style.width = `${pct}%`;
  healthBar.classList.toggle("low", pct <= 35);

  if (prevHealth !== null && state.health !== prevHealth) {
    healthBox.classList.remove("flash-up", "flash-down");
    void healthBox.offsetWidth;
    healthBox.classList.add(state.health > prevHealth ? "flash-up" : "flash-down");
  }

  const coinsEl = document.getElementById("sidebar-coins");
  const coinsBox = document.getElementById("vital-coins-box");
  coinsEl.textContent = String(state.coins);
  if (prevCoins !== null && state.coins !== prevCoins) {
    coinsBox.classList.remove("flash-up", "flash-down");
    void coinsBox.offsetWidth;
    coinsBox.classList.add(state.coins > prevCoins ? "flash-up" : "flash-down");
  }

  // Inventory
  document.getElementById("sidebar-capacity-label").textContent =
    `${state.inventory.length} / ${rules.inventory_capacity} items`;
  const invList = document.getElementById("sidebar-inventory");
  invList.replaceChildren();
  if (!invDetails.length) {
    invList.appendChild(el("li", "empty-muted", "Satchel is empty"));
  } else {
    for (const item of invDetails) {
      const li = el("li", "entity-item");
      const row = el("div", "entity-name-row");
      row.appendChild(el("span", "", item.name));
      if (item.consumable) {
        row.appendChild(el("span", "entity-sub", "consumable"));
      }
      li.appendChild(row);
      li.appendChild(el("div", "entity-sub", item.description));
      invList.appendChild(li);
    }
  }

  // Visible Room Items
  const roomItemsList = document.getElementById("sidebar-room-items");
  roomItemsList.replaceChildren();
  if (!room.visible_items.length) {
    roomItemsList.appendChild(el("li", "empty-muted", "Nothing loose nearby"));
  } else {
    for (const item of room.visible_items) {
      const li = el("li", "entity-item");
      const row = el("div", "entity-name-row");
      row.appendChild(el("span", "", item.name));
      row.appendChild(el("span", "entity-sub", item.portable ? "takeable" : "fixed"));
      li.appendChild(row);
      li.appendChild(el("div", "entity-sub", item.description));
      roomItemsList.appendChild(li);
    }
  }

  // Present NPCs (with shopkeeper stock!)
  const npcList = document.getElementById("sidebar-room-npcs");
  npcList.replaceChildren();
  if (!room.present_npcs.length) {
    npcList.appendChild(el("li", "empty-muted", "Nobody else here"));
  } else {
    for (const npc of room.present_npcs) {
      const li = el("li", "entity-item");
      const row = el("div", "entity-name-row");
      row.appendChild(el("span", "", npc.name));
      if (npc.is_merchant) {
        row.appendChild(el("span", "entity-sub", "Merchant"));
      }
      li.appendChild(row);
      li.appendChild(el("div", "entity-sub", npc.description));
      if (npc.is_merchant && npc.stock.length) {
        const stockText = npc.stock.map((s) => `${s.name} (${s.price}c)`).join(" · ");
        li.appendChild(el("div", "entity-sub", `Wares: ${stockText}`));
      }
      npcList.appendChild(li);
    }
  }
}

export function renderExampleChips(sessionDetails, onRunExample) {
  const bar = document.getElementById("example-chips-bar");
  bar.replaceChildren();
  if (!sessionDetails || sessionDetails.turn_count > 0 || sessionDetails.state.status !== "playing") {
    bar.classList.add("hidden");
    return;
  }

  const room = sessionDetails.room_info;
  const suggestions = ["look around"];
  const dirs = Object.keys(room.exits || {});
  if (dirs.length) suggestions.push(`go ${dirs[0]}`);
  const takeable = (room.visible_items || []).find((i) => i.portable);
  if (takeable) suggestions.push(`take ${takeable.name.toLowerCase()}`);
  if (room.present_npcs && room.present_npcs.length) {
    suggestions.push(`talk to ${room.present_npcs[0].name.toLowerCase()}`);
  }
  suggestions.push("inventory");

  bar.appendChild(el("span", "example-label", "Try:"));
  for (const cmd of suggestions.slice(0, 4)) {
    const chip = el("button", "suggestion-chip", cmd);
    chip.type = "button";
    chip.addEventListener("click", () => onRunExample(cmd));
    bar.appendChild(chip);
  }
  bar.classList.remove("hidden");
}

function buildOutcomeChips(entry) {
  const wrap = el("div", "outcome-chips");
  if (entry.needsClarification) {
    wrap.appendChild(el("span", "outcome-chip clarify", "Clarification Needed"));
    return wrap;
  }
  if (Array.isArray(entry.actions)) {
    for (const act of entry.actions) {
      const chip = el(
        "span",
        `outcome-chip ${act.valid ? "valid" : "invalid"}`,
        act.valid ? `${act.type} ✓` : `${act.type} blocked (${act.reason})`
      );
      wrap.appendChild(chip);
      if (act.valid && act.state_changes) {
        if (act.state_changes.health) {
          const d = act.state_changes.health.to - act.state_changes.health.from;
          if (d !== 0) {
            wrap.appendChild(el("span", "outcome-chip delta", `${d > 0 ? "+" : ""}${d} Health`));
          }
        }
        if (act.state_changes.coins) {
          const d = act.state_changes.coins.to - act.state_changes.coins.from;
          if (d !== 0) {
            wrap.appendChild(el("span", "outcome-chip delta", `${d > 0 ? "+" : ""}${d} Coins`));
          }
        }
        if (act.state_changes.inventory_added) {
          wrap.appendChild(el("span", "outcome-chip delta", `+ ${act.state_changes.inventory_added}`));
        }
        if (act.state_changes.inventory_removed) {
          wrap.appendChild(el("span", "outcome-chip delta", `- ${act.state_changes.inventory_removed}`));
        }
        if (act.state_changes.consumed_item) {
          wrap.appendChild(el("span", "outcome-chip delta", `Used ${act.state_changes.consumed_item}`));
        }
      }
    }
  }
  return wrap;
}

export function renderStoryFeed(
  history,
  sessionDetails,
  { isWaiting, onRetryLast, onNewGame, onOpenLoad }
) {
  const feed = document.getElementById("story-feed");
  feed.replaceChildren();

  history.forEach((entry, idx) => {
    if (idx > 0 && entry.kind === "player") {
      feed.appendChild(el("hr", "entry-turn-divider"));
    }

    const container = el("div", "story-entry");
    if (entry.kind === "player") {
      const card = el("div", "player-command-card");
      const row = el("div", "player-command-row");
      row.appendChild(el("span", "command-chevron", ">"));
      row.appendChild(el("span", "command-text", entry.text));
      card.appendChild(row);
      if (entry.time) {
        card.appendChild(el("div", "entry-meta-time", entry.time));
      }
      container.appendChild(card);
    } else if (entry.kind === "error") {
      const card = el("div", "narrator-card is-error");
      card.appendChild(el("p", "", entry.text));
      if (entry.retryCommand) {
        const retryBtn = el("button", "btn", "Retry Command");
        retryBtn.type = "button";
        retryBtn.style.marginTop = "8px";
        retryBtn.addEventListener("click", () => onRetryLast(entry.retryCommand));
        card.appendChild(retryBtn);
      }
      container.appendChild(card);
    } else {
      let variantClass = "";
      if (entry.isOpening) variantClass += " opening-prose";
      if (entry.needsClarification) variantClass += " is-clarification";
      else if (Array.isArray(entry.actions) && entry.actions.some((a) => !a.valid)) {
        variantClass += " is-rejected";
      } else if (
        Array.isArray(entry.actions) &&
        entry.actions.some((a) => a.type === "talk" || a.type === "trade")
      ) {
        variantClass += " is-trade";
      }

      const card = el("div", `narrator-card${variantClass}`);
      for (const para of String(entry.text || "").split(/\n{2,}/)) {
        if (para.trim()) card.appendChild(el("p", "", para.trim()));
      }
      const chips = buildOutcomeChips(entry);
      if (chips.childElementCount > 0) {
        card.appendChild(chips);
      }
      container.appendChild(card);
    }
    feed.appendChild(container);
  });

  if (isWaiting) {
    const waiting = el("div", "waiting-indicator");
    waiting.appendChild(el("span", "lantern-pulse"));
    waiting.appendChild(el("span", "", "The Game Master weighs your action…"));
    feed.appendChild(waiting);
  }

  if (sessionDetails && sessionDetails.state.status !== "playing") {
    const won = sessionDetails.state.status === "won";
    const banner = el("div", `terminal-banner ${won ? "won" : "lost"}`);
    banner.appendChild(
      el("h3", "terminal-title", won ? "Victory — The Chronicle Concludes" : "Defeat — The Light Fades")
    );
    banner.appendChild(
      el(
        "p",
        "",
        won
          ? "You completed the adventure with state verified by the deterministic engine."
          : "Your health reached zero. Start a new journey or load a saved chapter to continue."
      )
    );
    const actions = el("div", "terminal-actions");
    const newBtn = el("button", "btn btn-brass", "Begin New Journey");
    newBtn.type = "button";
    newBtn.addEventListener("click", onNewGame);
    const loadBtn = el("button", "btn", "Load Saved Chapter");
    loadBtn.type = "button";
    loadBtn.addEventListener("click", onOpenLoad);
    actions.appendChild(newBtn);
    actions.appendChild(loadBtn);
    banner.appendChild(actions);
    feed.appendChild(banner);
  }

  feed.scrollTop = feed.scrollHeight;
}

export function renderSaveSlotsModal(saves, { onLoadSlot, onDeleteSlot }) {
  const list = document.getElementById("save-slots-list");
  list.replaceChildren();

  if (!saves || !saves.length) {
    list.appendChild(el("div", "empty-muted", "No saved chapters found yet."));
    return;
  }

  for (const save of saves) {
    const row = el("div", "save-row");
    const info = el("div");
    info.appendChild(el("div", "entity-name-row", save.slot_name));
    info.appendChild(
      el(
        "div",
        "entity-sub",
        `Room: ${save.room} · HP ${save.health} · ${save.coins} coins · Turn ${save.turn_count} · ${formatTime(save.created_at)}`
      )
    );
    row.appendChild(info);

    const btns = el("div", "header-actions");
    const loadBtn = el("button", "btn btn-brass", "Load");
    loadBtn.type = "button";
    loadBtn.addEventListener("click", () => onLoadSlot(save.slot_name));

    const delBtn = el("button", "btn btn-danger", "Delete");
    delBtn.type = "button";
    delBtn.addEventListener("click", () => onDeleteSlot(save.slot_name));

    btns.appendChild(loadBtn);
    btns.appendChild(delBtn);
    row.appendChild(btns);
    list.appendChild(row);
  }
}
