---
version: 1
slug: "standalone-trainer-app-py"
primary_target: "standalone/trainer_app.py"
related_targets: []
---

# Surface Brief — Standalone Trainer Window

- Scope: `standalone/trainer_app.py` (native PyQt5 desktop window), mode: Operate
- Audience: *Cell to Singularity* players running this trainer beside the game, often pinned on top
- Job: read live currency values, perform safe single-shot add/set writes in the active scene, and offer lightweight one-click purchase helpers for ordinary players
- Proof: live values, scene-gated channels, connection core, timestamped status, read-back verification, native-affordability-gated bulk actions
- Constraints: preserve all widget attributes/behaviors referenced by `standalone/test_gui.py`; 12x5 model; three tabs (Trainer / Advanced / Diagnostics); zh/en; light/dark; `#1e1f22` & `#f4f5f7` tokens; Microsoft YaHei UI; global hotkeys & tray

## Direction contract

- **THESIS:** An evolution-research instrument native to *Cell to Singularity*, refusing the generic grey Windows utility panel. The world contributes only palette, type, density, and one signature move; navigation and controls stay standard native Qt.
- **OWN-WORLD:** Cosmic-tinted slate neutrals (indigo-slate dark, cool porcelain light) with bioluminescent teal as the single live/primary accent; violet for the active-scene chip and amber for mode/busy. Leading drawn channel glyphs, tabular value figures, framed scene readout. Recognizable with content removed by the core emblem + channel-strip rhythm.
- **STORY:** The player sees at a glance whether the core is linked, which simulation is active, and which currency channels are live — then types an amount and fires one safe write with immediate, unambiguous confirmation.
- **FIRST VIEWPORT:** A compact header band (drawn core sigil, product title + version chip, LED + connection/scene readout, utility buttons); three tabs (Trainer / Advanced / Diagnostics). Trainer tab: segmented Add/Set switch with hint, 12 channel rows (icon + name / live tabular value / amount input / action / hotkey chip), footer with primary Connect action and a pointer to Diagnostics. Advanced tab: two bordered action cards (Auto Unlock Research toggle / Bulk Upgrade Cards) driven by native purchase flow. Diagnostics tab: Save & Backup, 8-slot read-only Cry probe, operation log, plain-language FAQ, reset tools. Slim color-coded status bar.
- **FORM:** Operate surface, first ordered structure; `seed: c4f1f2e5660107ef` (assigned index 5 of grounded list; donation from boarding-pass challenger: a changed value holds its highlight until noticed).
- **FINISH:** "unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance"
