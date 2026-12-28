---
name: Cell to Singularity Trainer
description: Evolution console for safe single-shot currency writes in Cell to Singularity
colors:
  primary: "#2dd4bf"
  primary-deep: "#0a7369"
  neutral-bg: "#1e1f22"
  neutral-light: "#f4f5f7"
  surface-dark: "#202533"
  surface-light: "#ffffff"
  violet-accent: "#b9a8ff"
  amber-accent: "#f0b429"
  ok-light: "#126c33"
typography:
  body:
    fontFamily: "Microsoft YaHei UI, Microsoft YaHei"
    fontSize: "10pt"
    fontWeight: 400
  title:
    fontFamily: "Microsoft YaHei UI, Microsoft YaHei"
    fontSize: "13px"
    fontWeight: 700
  value:
    fontFamily: "Microsoft YaHei UI, Microsoft YaHei"
    fontSize: "11px"
    fontWeight: 700
rounded:
  sm: "6px"
  md: "8px"
  lg: "10px"
spacing:
  xs: "3px"
  sm: "8px"
  md: "10px"
  lg: "14px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "#052e2b"
    rounded: "{rounded.md}"
    padding: "6px 13px"
  button-primary-hover:
    backgroundColor: "#14b8a6"
  button-secondary:
    backgroundColor: "#272e40"
    textColor: "#edf1fa"
    rounded: "{rounded.md}"
    padding: "6px 13px"
  input:
    backgroundColor: "#171b26"
    textColor: "#edf1fa"
    rounded: "{rounded.sm}"
    padding: "4px 9px"
---

# Design System: Cell to Singularity Trainer

## Overview
**Creative North Star: "The Evolution Console."**

The standalone trainer is an instrument that belongs to *Cell to Singularity*'s universe — a research console watching living currency channels in an evolving simulation. Rather than a generic grey Windows utility panel, it reads as a calm, calibrated telemetry surface: a drawn core sigil anchors the header, live channel glyphs mark each currency, and a luminous core indicator reports the link to the game. The world contributes only palette, type, density, and one signature move; navigation and controls stay standard native Qt so a player already knows where everything is before they notice the world.

**Key Characteristics:**
- Cosmic-tinted slate neutrals with a single bioluminescent teal accent for live/primary state.
- Violet reserved for the active-scene chip, amber for the mode/backup emphasis; semantic green/red for status only.
- Authored vector glyphs echoing the game's real currency icons (Logits block-cross, Darwinium cube, Entropy radiating arrows, Ideas bulb, Metabits data cube, Knowledge amber, Mutagen spiked orb, Fossil ammonite, Dark Matter three orbs, Stardust sparkles; exploration event currencies use neutral concentric rings) in one consistent 1.45px stroke — never unicode symbols or pasted rasters.
- Tabular, right-aligned live value figures separated from the input controls by clear column rhythm.

## Colors
Deep-field neutrals tinted toward indigo in dark mode and cool porcelain in light mode, with bioluminescent teal carrying the live state.

### Primary
- **Bioluminescent Teal** (#2dd4bf dark / #0a7369 light): the connection core, active mode, primary Connect action, active channel glyphs, and live values. The single live/primary accent.
### Tertiary (semantic only)
- **Nebula Violet** (#b9a8ff dark / #5b3ec9 light, on #2a2547 / #ebe6fc soft): the active-scene badge only.
- **Energy Amber** (#f0b429 dark / #9a6400 light, on #3a2d16 / #fdf2d9 soft): Deep Backup emphasis and connecting/busy state.
- **Growth / Fault** (#4ade80 / #126c33; #f87171 / #dc2626): success and error status text only.
### Neutral
- **Window Ground** (#1e1f22 dark / #f4f5f7 light): outer frame anchor.
- **Header Band** (#191d29 / #e9eef7), **Surface** (#202533 / #ffffff), **Channel Row** (#222838 / #ffffff alternating), **Input Recess** (#171b26 / #f2f5fa), **Border** (#31394e / #d6dfec), **Text** (#edf1fa / #172033), **Muted** (#98a3bc / #5d6982).

**The Single Live Accent Rule.** Teal marks what is connected, available, and actionable; rows not usable in the current scene are hidden rather than dimmed, so the accent is never spent on dead channels. Violet and amber never appear decoratively — only as the scene chip and the backup/busy signal.

## Typography
**Microsoft YaHei UI** (fallback Microsoft YaHei) throughout, matching the Windows host and both zh/en scripts; one family, hierarchy by size and weight rather than face mixing.

### Hierarchy
- **App Title** (13px, bold): product identity in the header band.
- **Subtitle / Version Chip** (8–9px, muted): console tagline and `v52_46` badge.
- **Column Labels / Section Labels** (9px, bold, muted): table headers and diagnostics labels.
- **Channel Name** (10px, bold when active): currency label after its drawn glyph.
- **Live Value** (11px, bold when active, right-aligned): tabular figures that refresh in place every 1.5s.
- **Body / Controls** (10px): inputs, buttons, hotkey chips, status line.

## Layout
Single-window desktop console with a stable 5-column channel table: 10 base currency rows plus 1–4 event-currency rows discovered from the loaded exploration event (12–14 rows when everything is shown). When connected with a known scene, only rows usable in that scene are listed (Main Simulation 6, Dinosaur 4, Beyond 4, Exploration Event 2–6 depending on the active event's currency count), packed contiguously; the table and window height both follow the visible row count (5-row floor, screen-height cap), leaving no dead pane, and hidden rows keep their inputs and hotkeys. Outer margins 14px/12px; section spacing 10px. Header band carries identity at left and a framed connection/scene core module in the centre-right showing only **Connected / Not connected** plus the scene chip (PID lives in the status text's tooltip). Three tabs organize the workspace: **修改器 / Trainer** (currency writes), **高级 / Advanced** (lightweight one-click helpers), **诊断 / Diagnostics** (safety & support). The trainer tab pairs a segmented Add/Set switch with a plain-language "enter a number → click Add" hint above the table, which fixes Name (176px), Input (96px), Action (72px), Hotkey (108px) and stretches the live Value column; its footer holds **Connect**, **Back Up First**, and **Save Now** so common actions need no tab switch. The Advanced tab uses three scrollable roomy vertical cards (title, one-line description, large left-aligned button, live state pill) instead of dense paragraphs. The status bar keeps the elided action result, a **Log** button, and a single **Tools ▾** dropdown (Top, Compact, Theme, Language, Hide), eliminating bottom crowding. Compact mode reduces row height from 30px to 26px and hides the Advanced and Diagnostics tabs.

## Elevation & Depth
No drop shadows — depth comes from layered tonal surfaces (band → surface → elevated → recessed input) and 1px hairline borders, native to a Qt desktop instrument.

## Shapes
Soft, consistent radii: header band and tab pane 10px, core module and buttons 8px, inputs and chips 6px, core LED a 5px-radius circle drawn in QSS (never a unicode glyph). Channel strips are flat rectangular rows separated by a 1px hairline, with no one-sided accent bars.

## Components
- **Header Core Module**: framed readout with a drawn circular LED (`off` / `busy` / `on`), bold connection text, and violet scene chip; the single drawn core sigil anchors the header band at left.
- **Channel Row**: authored vector glyph + label, right-aligned live value, right-click quick-fill amount input, row action button, and hotkey chip; rows not usable in the current scene are removed from the table (table and window height follow the visible row count) rather than dimmed; a recently written channel holds a teal-tinted "lit until noticed" flash (~3.6s) — the signature move.
- **Segmented Mode Switch**: Add / Set as a joined two-segment control; active segment fills teal.
- **Primary / Secondary Buttons**: Connect and the Advanced one-click actions fill teal with dark ink; Save and utilities use elevated neutral; Deep Backup uses amber emphasis.
- **Advanced Action Cards**: three bordered cards pairing a bold title, a short plain-language description of the native purchase behavior, a teal action, and a live state pill (`运行中` / `待命` / `已停止`); Auto Unlock and Auto Upgrade are toggles that become amber-toned "Stop …" while on; no confirmation dialogs or technical fields.
- **Diagnostics Sections**: Save & Backup (Save Now / Deep Backup), 8-slot read-only Cry probe collapsed to a one-line prompt until probed + summary + Export Log, timestamped color-coded operation log, plain-language Common Questions, and Reset Tools (Clear Hotkeys / Reset Inputs). Scrollbars are subtle theme-matched hairlines.

## Do's and Don'ts
### Do:
- **Do** keep teal as the only live/primary accent and reserve violet for the scene chip and amber for backup/busy.
- **Do** draw icons as authored vector glyphs in one consistent stroke weight; never substitute unicode symbols or emoji.
- **Do** show only the rows usable in the current scene, packed contiguously, with both table and window height following the visible row count; keep hidden rows' inputs and hotkeys intact for when the scene returns.
- **Do** pair every write with an immediate timestamped status line and a brief held highlight on the changed channel.

### Don't:
- **Don't** add side accent bars on rows, gradient text, or drop shadows — depth is tonal layering and hairlines.
- **Don't** use decorative neon glow or turn the console into a game HUD costume; standard native Qt controls govern navigation and interaction.
- **Don't** break the bilingual (zh/en), light/dark, or test compatibility contract (`#1e1f22`, `#f4f5f7`, Microsoft YaHei UI, widget attributes).
