# Product

<!-- impeccable:product-schema 1 -->

## Platform

desktop (Windows native, PyQt5 — outside the web/ios/android/adaptive catalog; design method applies, native capture via QWidget.grab())

## Users

Players of the idle/evolution game *Cell to Singularity* (version `52_46`) on Windows who want to adjust in-game currencies while playing. They run the game and this trainer side by side, often with the trainer pinned on top, and act quickly via typed amounts, row buttons, or global hotkeys without leaving the game.

## Product Purpose

A local Windows trainer that reads live currency values from the running game and performs single-shot, bounded writes (add or set) to 11 currency channels across the game's scenes, plus read-only Cry-slot diagnostics, save-now / deep-backup, and configuration persistence. Success = the right currency changed safely in the current scene, with immediate, unambiguous feedback.

## Positioning

 ships two equivalent surfaces from one source of truth: a self-contained standalone exe (in-process Mono bridge via injected DLL + named pipe, no Cheat Engine) and a Cheat Engine table with embedded Lua. All writes are single-shot with upper-bound protection, NaN/∞ rejection, and read-back verification — never frozen/locked values.

## Operating Context

- Runs next to the game window; "置顶 / Top" keeps it visible over the game; "隐藏 / Hide" or Ctrl+Alt+H sends it to the system tray.
- Connection state (off / connecting / connected·PID) and current scene drive which of the 11 currency rows are enabled; unavailable rows are greyed with a hint.
- Values refresh every 1.5s in-row; inputs accept plain numbers and scientific notation (`1e6`, `1e9`), Enter executes, right-click offers quick fills.
- Global hotkeys are user-assigned per row (none by default); Ctrl+Alt+H is reserved for hide/show.
- Save version in `savedGames.gd` is checked against target `52_46` on launch; mismatch warns but does not block.

## Capabilities and Constraints

- Fixed 11 currency rows × 5 columns (Currency / Value / Input / Action / Hotkey); row count never changes across scenes (stable window height).
- Modes: 增加 (Add) and 设为 (Set); Mutagen / Dark Matter are add-only.
- Diagnostics tab: 8 Cry slots read-only probe, probe summary, `导出日志 / Export Log` to `probe_log.txt`, and an operation log.
- Compact mode: smaller rows + hides the diagnostics tab.
- Light / Dark themes (default follows system), Chinese / English instant toggle, QSettings persistence (inputs, hotkeys, mode, tab, topmost, compact, theme, language, geometry).
- **Hard compatibility constraints from `standalone/test_gui.py`:** attribute names (`model`, `edits`, `action_buttons`, `hotkey_buttons`, `connText`, `connDot` with `state` property, `btn_*`, `tabs`, `main_page`, `diag_page`, `status_label`, `status`, `probe_table`, etc.), model dimensions (11×5) and headers, tab titles, hotkey capture/clear semantics, and QSS containing `#1e1f22` (dark) and `#f4f5f7` (light) must be preserved. Font family must remain Microsoft YaHei UI / Microsoft YaHei.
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

- **Safety before power:** single-shot bounded writes with read-back verification; never silently corrupt a save.
- **Scene truth is authoritative:** live scene + connection state determine what is actionable, shown immediately in-row.
- **Fast, keyboard-friendly operation:** Enter to execute, quick-fill inputs, global hotkeys, pinned-on-top.
- **Honest feedback:** every action produces a timestamped, color-coded status line; diagnostics are explicitly read-only.
- **Two languages, two themes, one behavior:** parity across zh/en and light/dark with persisted preferences.
