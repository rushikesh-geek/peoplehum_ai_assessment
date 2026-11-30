# LANTERN — THE SILENT BEACON: Authoritative World & Engine Rules

> **Provenance Notice:** The candidate-specific starter kit was not supplied. This document and [`world.yaml`](world.yaml) constitute the complete, internally consistent **candidate-authored fallback world** created in accordance with the assessment brief's documented-assumption rule.

---

## 1. World Overview & Geography

**LANTERN — The Silent Beacon** comprises **8 rooms**, **12 unique items**, **2 locked doors** with **2 matching keys**, and **1 fixed-price shopkeeper**.

| Room ID | Display Name | Exits | Notes |
| --- | --- | --- | --- |
| `harbor_gate` | Harbor Gate | `east` -> `salt_market`, `south` -> `tide_steps`, `north` -> `archive_hall` *(locked: `iron_grate`)* | Starting room |
| `salt_market` | Saltwind Exchange | `west` -> `harbor_gate` | Houses **Maren the Harbor Chandler** |
| `tide_steps` | Tide-Washed Steps | `north` -> `harbor_gate`, `east` -> `boathouse` | **Hazard:** `-3` HP on entry unless carrying `oilskin_coat` |
| `boathouse` | Sunken Boathouse | `west` -> `tide_steps` | Holds `iron_gate_key` & `silver_locket` |
| `archive_hall` | Keeper's Archive | `south` -> `harbor_gate` *(locked: `iron_grate`)*, `up` -> `gear_loft` | Holds `prism_lens` & `winding_crank` |
| `gear_loft` | Clockwork Gear Loft | `down` -> `archive_hall`, `up` -> `lantern_gallery` *(locked: `brass_hatch`)* | Clockwork site + holds `brass_hatch_key` |
| `lantern_gallery` | Storm Gallery | `down` -> `gear_loft` *(locked: `brass_hatch`)*, `up` -> `beacon_crown` | Upper storm gallery |
| `beacon_crown` | The Beacon Crown | `down` -> `lantern_gallery` | Beacon housing & **Win Location** |

---

## 2. Starting State

- `room`: `"harbor_gate"`
- `inventory`: `[]`
- `health`: `10` (bounded `[0, 10]`)
- `coins`: `5` (non-negative)
- `flags`: `{}`
- `status`: `"playing"`

---

## 3. Permitted Action Types (Exact 8)

1. `move` (`direction`): Traverse an existing exit from the current room.
2. `take` (`item`): Pick up a portable item located in the current room if capacity permits (`max 5`).
3. `drop` (`item`): Place a carried item into the current room.
4. `use` (`item`, optional `target`): Activate an item from inventory subject to location, target, and prerequisite flags.
5. `talk` (`npc`, optional `topic`): Speak with a present NPC (with optional topic such as `tide`, `beacon`, or `keys`).
6. `trade` (`npc`, `operation`: `"buy"` | `"sell"`, `item`, `quantity`: `1`): Trade with a present merchant at fixed prices.
7. `look` (optional `target`): Inspect the current room, carried/visible item, present NPC, or exit.
8. `inventory`: Inspect carried items, satchel capacity (`x/5`), and coin count.

---

## 4. Core Rule-Engine Invariants

1. **Movement & Locked Doors:**
   - Only exits defined on the current room may be traversed.
   - `iron_grate` (`harbor_gate:north` <-> `archive_hall:south`) requires `iron_gate_key`.
   - `brass_hatch` (`gear_loft:up` <-> `lantern_gallery:down`) requires `brass_hatch_key`.
   - `unlock_mode: "either"`: A locked door unlocks permanently (and bidirectionally across its shared `door_id`) either when the player uses the matching key in the doorway room or moves through it while carrying the matching key. Keys are **not** consumed on unlock.
2. **Inventory & Item Conservation:**
   - Maximum capacity is **5 items**.
   - Non-portable items (`harbor_bell`) cannot be taken.
   - Every non-consumed item out of the 12 defined items exists in **exactly one** location at all times: a room's floor, player inventory, or Maren's shop stock.
   - Only explicitly marked consumables (`sea_salt_biscuit`, `herbal_draught`, `ember_flask`) may move into `consumed_items` upon valid `use`.
3. **Health & Defeat:**
   - Health is strictly clamped to `[0, 10]`.
   - Entering `tide_steps` without `oilskin_coat` deals `-3` health.
   - Eating `sea_salt_biscuit` heals `+2` health (consumable); drinking `herbal_draught` heals `+4` health (consumable).
   - Reaching `health == 0` immediately transitions `status` to `"lost"`.
4. **Coins & Fixed-Price Trading (Maren in `salt_market`):**
   - Coins can never go negative and change **only** through valid `trade` actions.
   - Maren's starting stock & prices:
     - `oilskin_coat`: `3` coins
     - `herbal_draught`: `2` coins
     - `ember_flask`: `4` coins
   - **Sell Pricing & Rounding:** Maren buys portable carried items with `value > 0` at `floor(value * 0.5)`:
     - `driftwood_ledger` (`value 2`) -> `1` coin
     - `tarnished_compass` (`value 4`) -> `2` coins
     - `sea_salt_biscuit` (`value 2`) -> `1` coin
     - `winding_crank` (`value 4`) -> `2` coins
     - `prism_lens` (`value 5`) -> `2` coins
     - `silver_locket` (`value 6`) -> `3` coins
     - `oilskin_coat` (`value 3`) -> `1` coin
     - `herbal_draught` (`value 2`) -> `1` coin
     - `ember_flask` (`value 4`) -> `2` coins
     - Items with `value == 0` (`iron_gate_key`, `brass_hatch_key`) are refused (`merchant_refuses_item`).
5. **Multi-Action Execution:**
   - Actions execute sequentially in original order.
   - Execution halts immediately upon the first invalid action or terminal state transition; earlier valid changes persist, later actions do not run, and only attempted actions are returned.
6. **Victory & Terminal Freeze:**
   - Victory requires reaching `beacon_crown` with **all three** flags set (`mechanism_wound: true`, `lens_fitted: true`, `beacon_lit: true`), achieved by:
     1. Using `winding_crank` inside `gear_loft` -> `mechanism_wound: true`.
     2. Using `prism_lens` inside `beacon_crown` -> `lens_fitted: true`.
     3. Using `ember_flask` inside `beacon_crown` once both flags hold -> consumes `ember_flask`, sets `beacon_lit: true`, and transitions `status` to `"won"`.
   - Once `status` is `"won"` or `"lost"`, no further actions execute and state cannot mutate.
