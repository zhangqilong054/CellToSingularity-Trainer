# Product

<!-- impeccable:product-schema 1 -->

## Platform

desktop (Windows native, PyQt5 — outside the web/ios/android/adaptive catalog; design method applies, native capture via QWidget.grab())

## Users

Players of the idle/evolution game *Cell to Singularity* (version `52_46`) on Windows who want to adjust in-game currencies while playing. They run the game and this trainer side by side, often with the trainer pinned on top, and act quickly via typed amounts, row buttons, or global hotkeys without leaving the game.

## Product Purpose

A local Windows trainer for ordinary players that reads live currency values from the running game and performs single-shot, bounded writes (add or set) to the base currency channels plus the loaded exploration event's 1–4 currency channels (discovered dynamically from LTEData, defaulting to 2). It also offers lightweight helpers (auto unlock research, auto upgrade cards, one-shot Time Flux) that go through the game's native purchase / payout flow, plus save-now / deep-backup, read-only Cry-slot diagnostics, plain-language FAQ, reset tools, and configuration persistence. Success = the right currency changed safely in the current scene, or tedious purchases completed without ever exceeding what the player can afford, with immediate, unambiguous feedback. Professional/hardcore features (speedhack, raw slot writes, symbol/offset browsing) are intentionally out of scope — those belong in Cheat Engine.

## Positioning

 ships two equivalent surfaces from one source of truth: a self-contained standalone exe (in-process Mono bridge via injected DLL + named pipe, no Cheat Engine) and a Cheat Engine table with embedded Lua. All writes are single-shot with upper-bound protection and NaN/∞ rejection — never frozen/locked values; direct Cry-slot writes additionally perform post-write read-back verification.

## Operating Context

- Runs next to the game window; "置顶 / Top" keeps it visible over the game; "隐藏 / Hide" or Ctrl+Alt+H sends it to the system tray.
- Connection state (Not connected / Connecting… / Connected — PID only in the status text's tooltip) and current scene drive which currency rows are shown: once connected and the scene is known, only rows usable in that scene appear (base rows + the scene's currency + the event-currency rows enabled by the active event), packed contiguously; in the CE version the window height shrinks to match, while in the standalone version the table resizes between a 5-row minimum and the visible row count with a fixed window height. When disconnected or the scene is unknown, all rows appear (10 base rows plus the loaded event's 1–4 currency rows). Hidden rows keep their inputs and hotkeys in the model. Entropy (Main Simulation) and Stardust (Beyond) are separate rows that share the underlying field.
- Values refresh every 1.5s in-row; inputs accept plain numbers and scientific notation (`1e6`, `1e9`), Enter executes, right-click offers quick fills.
- Global hotkeys are user-assigned per row (none by default); Ctrl+Alt+H is reserved for hide/show.
- Save version in `savedGames.gd` is checked against target `52_46` on launch; mismatch warns but does not block.

## Capabilities and Constraints

- Three tabs: 修改器 (Trainer — base currency writes), 高级 (Advanced — one-click helpers), 诊断 (Diagnostics — safety & support).
- 5 columns (Currency / Value / Input / Action / Hotkey); 10 base rows are always present and event-currency rows follow the loaded event's `LTEData.currencyCount` (1–4, default 2 → 12–14 rows when everything is shown). When connected with a known scene, only the rows usable in that scene are displayed (Main Simulation 6, Dinosaur 4, Beyond 4, Exploration Event 2–6 depending on the active event's currency count), packed contiguously with the table sizing between a 5-row minimum and the visible row count while the window height stays fixed; hidden rows keep their inputs and hotkeys. Row labels for event currencies use the event's icon names (e.g. 探索活动货币①（EmojiTwo_4）).
- Modes: 增加 (Add) and 设为 (Set); Mutagen / Dark Matter are add-only.
- Advanced tab: `自动解锁研究 / Auto Unlock Research` (Main Simulation only, toggle-style: while on, re-reads the runtime `ResearchStore.allItems` display list each round, buys each affordable research node via `CanPlayerAffordItem` + `BuyItemWithoutCacheRefresh`, replays `OnItemBought` / `AfterBuy` on the Unity main thread after each round so newly unlocked nodes appear and are bought in the next round, and keeps standing by when nothing is affordable; `ResearchStore.GetCount` is used as a cheap idle probe; turning it off stops the current run; saves are queued) and `自动升级卡片 / Auto Upgrade Cards` (toggle-style in Mesozoic Valley / Beyond: a single `ItemInfo.get_items()` call plus batched memory reads prefilters ready and affordable cards — applying no category filter in Beyond (native `IsReadyToRankUp`/`UpgradeCard` also ignore category, covering both `s_*` series boosts with `category=1` and `beyond_dispatch_*` with `category=12`; Main Simulation stays at `2/5`), avoiding per-candidate `FindItem` over ~4000 save strings — then confirms with native `IsReadyToRankUp` and upgrades via `UpgradeCard` on the Unity main thread, letting `UpgradeCard`'s native `BuyPrice` decide affordability with the game's `science`/`darkMatter` card-price table; resumes as cards are collected or currency grows, stands by when nothing is upgradable, and stops when toggled off; never alters collection progress or simulates draws) and `时光流动 / Time Flux` (one-shot with adjustable simulated duration 0.1–24h, default 1h: temporarily sets the native `UpgradeStatsGlobalBoosts.cachedFluxTimeMultiplier` cache via `UpgradeStatsManager::get_globalBoosts()` and freezes its 0.25s recompute stamp so the next `RowTimeWarpBoost.UpdateView` picks up the chosen hours, then triggers `MINVOKE DailyRewards::InstantTimeFlux(I:0, P:0)` — the game's own free-claim entry — which executes on the Unity main thread and internally performs `FindObjectOfType<RowTimeWarpBoost>()` + `FreeClaim()`, switching to the Dashboard Boost panel; restores the original cache and stamp in `finally`; skips Darwinium cost and `fluxcooldown` without writing currency directly, checks the `RowTimeWarpBoost.timeWarpInProgress` static lock before triggering to avoid coroutine re-entry, and waits ~4.5s for the native animation while the in-game reward popup's OK button clears the lock; UnityEngine.Object lookup APIs are deliberately never invoked via MonoBridge reflection because that crashes Unity; Beyond is explicitly excluded (`beyond_unsupported`) because `BoostStore::Init` deactivates the entire Time Flux UI container there and forcing it active leaves the native coroutine holding `DisableUIInput` with no reachable reward popup, locking the game; mutually exclusive with both auto toggles). Both auto helpers rely entirely on native affordability checks — no price reimplementation, no secondary confirmation, no backup interception. Bridge/reflection errors are reported as their own error reason rather than being disguised as "not enough currency"; the C bridge flattens .NET exception stack traces into one line and the client drains any legacy multi-line stack tails so a reflection error can never desynchronize the pipe; single-card exceptions are skipped so one bad item does not abort the whole batch. Note: `ItemInfo.FindLeastExpensiveNewRelativeNode` is an income-relative heuristic and can return off-scene items (e.g. dinosaur cards), so it is intentionally not used as the purchase source.
- Diagnostics tab: save now / deep backup, 8 Cry slots read-only probe + probe summary + `导出日志 / Export Log` to `probe_log.txt`, operation log, plain-language FAQ (no low-level fields), and reset tools (clear hotkeys, reset inputs).
- Beginner-friendly Trainer footer: quick **先备份 / Back Up First** and **立即保存 / Save Now** buttons next to Connect, plus a plain-language "enter a number → click Add" hint.
- Advanced tab cards: roomy vertical layout with a one-line plain-language description and a large primary button each; detailed mechanics stay in button tooltips.
- Compact mode: smaller rows (30px → 26px) + hides the advanced and diagnostics tabs.
- Status bar: single-line action result at left, one **工具 ▾ / Tools ▾** dropdown at right containing Top, Compact, Theme, Language, Hide; clicking the status message opens the Diagnostics operation log.
- Light / Dark themes (default follows system), Chinese / English instant toggle, QSettings persistence (inputs, hotkeys, mode, tab, topmost, compact, theme, language, geometry).
- **Hard compatibility constraints from `standalone/test_gui.py`:** attribute names (`model`, `edits`, `action_buttons`, `hotkey_buttons`, `connText`, `connDot` with `state` property, `btn_*`, `tabs`, `main_page`, `advanced_page`, `diag_page`, `status_label`, `status`, `probe_table`, etc.), model dimensions (base 10 + 1–4 event rows × 5; 12×5 by default) and headers, tab titles, hotkey capture/clear semantics, and QSS containing `#1e1f22` (dark) and `#f4f5f7` (light) must be preserved. Font family must remain Microsoft YaHei UI / Microsoft YaHei.
- Scope of this redesign: standalone PyQt5 UI only (`standalone/trainer_app.py`); `trainer.lua` CE panel untouched.

## Brand Commitments

- Game identity: *Cell to Singularity* — cosmic evolution from single cell to singularity; a living universe of bioluminescence, nebulae, and energy channels. Visual direction should feel native to that world rather than a generic grey Windows utility.
- User-stated redesign goals: close the gap between the UI and the game's character; improve information hierarchy and readability; modernize the whole look.
- User-approved latitude: layout structure may be refactored as long as all functionality, bilingual support, themes, and existing tests stay compatible.

## Evidence on Hand

- `README.md`, `README.en.md`, `standalone/README.md` — full feature, architecture, and usage specs.
- `docs/CURRENCY_MAP.md` — currency-to-memory mapping.
- `standalone/test_gui.py` — offscreen GUI smoke test encoding the compatibility contract.
- `standalone/test_core.py`, `standalone/test_bridge.py` — core and protocol tests.
- Working baseline build in `dist/CellToSingularity_Trainer.exe`.

## Product Principles

- **Safety before power:** single-shot bounded writes with read-back verification on direct Cry-slot writes; never silently corrupt a save.
- **Scene truth is authoritative:** live scene + connection state determine what is shown and actionable, shown immediately in-row.
- **Fast, keyboard-friendly operation:** Enter to execute, quick-fill inputs, global hotkeys, pinned-on-top.
- **Honest feedback:** every action produces a timestamped, color-coded status line; diagnostics are explicitly read-only.
- **Two languages, two themes, one behavior:** parity across zh/en and light/dark with persisted preferences.
