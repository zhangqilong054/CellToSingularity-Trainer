[简体中文](README.md) | English

# Cell to Singularity Trainer

A local Windows trainer for *Cell to Singularity*, targeting game version `52_46`:

| Artifact | Path | Dependency | Description |
|---|---|---|---|
| **CE table** | `dist/CellToSingularity_Trainer.CT` | Cheat Engine 7.x | All logic embedded in `LuaScript` |
| **Standalone trainer** | `dist/CellToSingularity_Trainer.exe` | None (self-contained) | Process attach + in-process Mono bridge, no Cheat Engine required |

## Currency mapping

| Scene | Currency | Write target |
|---|---|---|
| Global | Logits | `ModifyLogits(double,bool)` |
| Global | Darwinium | `ModifyDarwiniumAmount(double,bool)` |
| Main Simulation | Entropy | `Cry.backingA` (BigDouble) |
| Main Simulation | Ideas | `Cry.backingB` (BigDouble) |
| Main Simulation | Metabits | `Cry.d` (double) |
| Main Simulation | Knowledge | `Cry.g` (`bank_g`) |
| Mesozoic Valley | Fossils | `Cry.f` |
| Mesozoic Valley | Mutagens | `GiveScience(double)` → `stat_stored_muta` |
| Beyond | Stardust | `Cry.backingA` (BigDouble) |
| Beyond | Dark Matter | `GiveDarkmatter(double)` → `stat_stored_dark` |
| Exploration Events | Event Currencies ①–④ (dynamic per event) | `Cry.backingA` / `Cry.backingB` (BigDouble), `Cry.e` / `Cry.f` (double) |

See [`docs/CURRENCY_MAP.md`](docs/CURRENCY_MAP.md) for details.

## Directory structure

```
.
├── CellToSingularity_Trainer.CT   # CE table source (output of build_ct.py)
├── trainer.lua                    # Main Lua logic embedded in the CE table
├── smoke_test.lua / test_lua.py   # CE API stub smoke tests and unit tests
├── build_ct.py / check_lua.py / run_lua.py  # Packaging and verification tools
├── standalone/                    # Standalone trainer source (C bridge DLL + Python host)
├── dist/                          # Deliverables: CE table + standalone exe
├── docs/                          # Currency mapping and reverse-engineering notes
└── _probe/                        # IL dumps, string/field scans, and other RE materials
```

## Quick start

1. Launch the game, then load `dist/CellToSingularity_Trainer.CT` (or run `dist/CellToSingularity_Trainer.exe`).
2. Once the top bar shows the connection status and current scene, each currency row displays its live value in place; only currencies usable in the current scene are shown (base currencies + the scene's own currency + the event-currency rows enabled by the active event). Rows are packed contiguously; the CE window height shrinks with the row count, while the standalone table resizes between a 5-row minimum and the current row count with a fixed window height. Inputs and hotkeys for hidden rows are kept when you switch back.
3. Enter a value, choose **Add** or **Set (overwrite)**, then click the row button, press Enter, or use a hotkey. Hotkeys have no defaults — click the hotkey column to assign your own.
4. Click **Back up first** before editing; **Save now** flushes to disk on demand (both are directly on the standalone Trainer tab, with duplicates in Diagnostics). The standalone top bar shows only **Connected / Not connected** plus the current scene (hover the status text for the PID), and the status bar keeps just the action result and a single **Tools ▾** menu (Top, Compact, Theme, Language, Hide). In the CE version, speed, slot probing, notes, and the action log are grouped under the collapsible **Advanced** section, and the top bar offers **Always on top** / **Hide (Ctrl+Alt+H)**. The standalone version has **Trainer / Advanced / Diagnostics** tabs, plus a system tray, compact mode, and light/dark themes. Its **Advanced** tab uses roomy cards with large buttons for **Auto Unlock** (keeps buying affordable research nodes automatically; newly unlocked nodes and growing currency are picked up without another click until you turn it off), **Auto Upgrade Cards** (keeps upgrading ready and affordable cards in Mesozoic Valley / Beyond as progress or currency grows, standing by until you turn it off), and **Time Flux** (adjustable simulated duration 0.1–24 hours, default 1 hour; one click settles a production payout for that duration with no Darwinium cost or cooldown; Main Simulation / Mesozoic Valley only; click OK in-game before triggering again).
5. Both versions support Simplified Chinese / English: the language button shows the current language (`简体中文` / `English`; CE top bar, standalone status bar); click it to switch. UI text, currency names, scene names, prompts, dialogs, and the action log refresh immediately, and the choice is remembered (CE: `lang` setting; standalone: `QSettings` key `language`). On first launch it follows the system language (English on non-Chinese systems).

## Build & verify

```bash
# CE table: syntax / unit / smoke / consistency checks (lua53-64.dll is auto-discovered; set CE_LUA_DLL to override)
python check_lua.py trainer.lua
python check_lua.py smoke_test.lua
python test_lua.py
python run_lua.py smoke_test.lua
python build_ct.py

# Standalone trainer: protocol self-test / business unit tests / GUI smoke / packaging
python -u standalone/test_bridge.py
python standalone/test_core.py
python standalone/test_gui.py
python standalone/build.py
```

> Windows CMD / PowerShell does not support the `QT_QPA_PLATFORM=offscreen` prefix; `test_gui.py` sets the offscreen platform itself, so `python standalone/test_gui.py` works directly (the prefix remains valid under Bash).

The standalone version injects `mono_bridge.dll` to call Mono's embedding API inside the game process and communicates with the host over a named pipe, serving as an equivalent replacement for CE's `MonoDataCollector`. It omits CE's Speedhack multiplier; all other features — currencies, scene visibility, add/set, in-place live values, read-only Cry probing, and save buttons — share the same source. The UI uses a table model with Trainer/Advanced/Diagnostics tabs, a single-line status bar with utilities in a Tools menu, system tray, switchable themes, and persistent settings. See [`standalone/README.md`](standalone/README.md).

All writes are **single writes** (no freeze/lock), with upper-bound protection and NaN/∞ rejection; direct Cry-slot writes additionally perform post-write read-back verification, while calls into native game methods (e.g. `ModifyLogits`, `GiveScience`) are handled by the game itself.

On startup both versions read `saveVersion` from `savedGames.gd` and compare it against the target version `52_46`: a mismatch shows a warning dialog but the trainer remains usable; if no version is found, the check is skipped.
