# React + Vite

This template provides a minimal setup to get React working in Vite with HMR and some Oxlint rules.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the Oxlint configuration

If you are developing a production application, we recommend using TypeScript with type-aware lint rules enabled. Check out the [TS template](https://github.com/vitejs/vite/tree/main/packages/create-vite/template-react-ts) for information on how to integrate TypeScript and Oxlint's TypeScript related rules in your project.

## Theme (SATIM light and dark)

The dashboard follows the SATIM palette (logo red `#d54341` on white) and has a light and a dark
theme. The header button switches them; the choice is saved in `localStorage` (`satim-theme`), and
without a saved choice the system preference is used. `index.html` applies it before the first paint.

**Use the semantic colour tokens, never fixed Tailwind colours** (`slate-100`, `rose-300`, hex values),
or the screen breaks in one of the themes. Values are in `src/index.css`.

| Token | Use |
|---|---|
| `canvas`, `surface`, `surface-2`, `surface-3`, `line` | page, panels, inputs and hover, active, borders |
| `fg`, `fg-2`, `muted`, `subtle` | text, from strongest to faintest (all at least 4.5:1) |
| `brand`, `brand-fg`, `on-brand` | SATIM red fills (buttons, active tab), red text and icons, text on red |
| `critical`, `warning`, `success`, `info`, `neutral` | status fills, bars, dots, tints (`bg-critical/15`) |
| `critical-fg`, `warning-fg`, `success-fg`, `info-fg` | status text |
| `series` | main line in charts (charts use `var(--color-…)`) |

Brand red and `critical` are deliberately different reds: the brand marks SATIM controls, `critical`
marks problems and always comes with a label. The printable reports (`MerchantReportModal`, the
`<article>` in `ReportsPage`) stay white paper in both themes and keep fixed colours on purpose.

### Layout

The red brand bar (`components/Header.jsx`) is `--header-h` tall (set in `index.css`). Pages are listed
in a left sidebar (`components/Sidebar.jsx`, the `TABS` list) with the system status at its bottom.
The button at the left of the brand bar hides or shows it: on wide screens (`lg` and up) the page
content then takes the full width and the choice is saved (`satim-sidebar`); on narrow screens the
sidebar opens over the page and closes when a page is picked. To add a page, add it to `TABS` with a
`lucide-react` icon.
