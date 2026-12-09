---
modality: companion
runtime: tauri-win11
chroma: committed
icon_source: inline-duotone
banned_hex: ["#0f1218", "#171b23"]
---

# DESIGN.md — Soul Desktop

## 1. Visual World
- **Material**: Warm obsidian & tactile porcelain (candlelit personal companion instrument).
- **Color Strategy**: Committed warm neutrals — Dark `#141311 / #1c1a17 / #e5b368` (default) and Light `#f7f5f0 / #ffffff / #b86b24`.
- **Typography Tension**: Offline local system stack (`Inter`, `SF Pro Text`, `Segoe UI Variable`, `PingFang SC`, `Microsoft YaHei UI`), balanced headings, `tabular-nums` on badges/counts.
- **Native Motion**: `cubic-bezier(0.22, 1, 0.36, 1)` Chromium 110 baseline enhanced via `@supports` CSS `linear()` springs (`--ease-snappy`, `--ease-silky`) + `scale(0.96)` tactile press.
- **Signature Anchor**: 17 offline pixel-grid-aligned `24×24` Duotone SVG icons + warm amber luminous active rail indicator bar.
- **Anti-Persona**: Must NEVER revert to cold blue-slate `#0f1218` engineering brick or crude 2-line wireframe SVGs.

## 2. Platform & Hard Boundaries
- 100% offline WebView (zero remote webfonts or icon CDNs).
- Chromium 110+ safe: every `oklch()` / `linear()` must sit inside `@supports` with sRGB / `cubic-bezier` baseline.
- Never pass `--force-high-performance-gpu` on Win11 WebView2.
