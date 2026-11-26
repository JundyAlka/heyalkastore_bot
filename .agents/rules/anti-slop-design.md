# HeyAlk Store — Anti-AI-Slop Design & UI Craft Rule

Derived from globally installed design skills (`antislop-ui`, `impeccable`, `frontend-design`, `ui-ux-pro-max`, `design-taste-frontend`, `emil-design-eng`, `web-design-guidelines`, `stop-slop`).

## 1. Visual Hierarchy & 3-Tier Surface Discipline
- **No card-in-card gradient soup**: Primary `.card` panels carry subtle architectural Midnight Blue Glass (`rgba(11, 22, 52, 0.84)` dark / `rgba(255, 255, 255, 0.94)` light) with a crisp hairline specular top rim. Nested sub-cards (`.setting-card`, `.canva-setting-card`, `.channel-switch-row`, `.bot-panel-controls-card`, modal inner sections) MUST sit on calm, matte recessed inset surfaces with zero competing radial gradients.
- **Reserve Aurora gradients & blur**: Keep rich Aurora Mesh strictly for focal banners (`.overview-welcome-banner`, `.interactions-banner`) and active primary actions (`.btn-accent`, active nav pill). Never apply `backdrop-filter` to scrolling cards, table rows, or buttons (60fps mobile guarantee).
- **Grounded depth over neon bloom**: Replace wide colored outer glows (`0 0 42px`) on modals, toasts, and switches with realistic offset shadows + hairline borders (`1px solid var(--aurora-border)`).

## 2. Typography Pairing & Precision
- **Display & Headings**: `Plus Jakarta Sans` (`font-weight: 700`, tight `-0.025em` tracking, `text-wrap: balance`, solid high-contrast foreground instead of cheesy gradient-fill headings).
- **Interface Body**: `Inter` (clean legibility at `13px–14px`).
- **Technical Identifiers & Numbers**: `JetBrains Mono` for Chat IDs, invite URLs, API keys, QRIS strings, timestamps; `font-variant-numeric: tabular-nums` on every KPI, currency amount, margin, and table column.

## 3. Crafted Forms, Inputs & Controls
- **Uniform Control Rhythm**: Inputs and `<select>` dropdowns share consistent `40px` height (`11px` radius), subtle inner shadow, clean `12px` labels with `6px` bottom margin, double-ring `:focus-visible` halo (`#2b5eff`), and custom SVG `<select>` chevrons (never raw OS select arrows).
- **Tactile Feedback (`emil-design-eng`)**: Explicit transitions (`160ms cubic-bezier(0.23, 1, 0.32, 1)` — never `transition: all`), subtle `:active { transform: scale(0.97); }`, zero infinite decorative pulse animations on static indicators.
- **Browser Surfaces**: Theme scrollbars, `::selection`, `caret-color`, and `color-scheme` (`dark` / `light`) consistently.

## 4. Layout Hygiene & Copy
- Toasts anchor bottom-right (`bottom: 24px; right: 24px` desktop, above bottom nav on mobile) so they never overlap the topbar bell badge or user profile.
- Every section and modal must pass Desktop (`1440px`), Tablet (`768px–1024px`), and Mobile (`390px`) with zero horizontal overflow (`scrollWidth <= innerWidth`).
- Maintain existing element IDs, JS handlers, and API contracts while tightening copy, alignment, and contrast.

## 5. Zero Raw Emoji Chrome (SVG Icon Sprite Standard)
- Never use raw Unicode emojis (`🤖`, `📊`, `📦`, `💳`, `🔑`, `🔄`, `⚡`, etc.) for brand logos, sidebar navigation items, topbar pills, action buttons, KPI icon boxes, or section headers. Use the unified SVG sprite (`<svg class="ui-ic"><use href="#ic-..."/></svg>`) at `1.8px` stroke and monochrome `currentColor`.
- Only keep emojis inside user-configurable Telegram message templates, Telegram live preview bubbles, and explicit Telegram icon pickers.
