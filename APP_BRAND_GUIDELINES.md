# Bugster App Brand Guidelines

This document outlines the UI/UX design language specifically for the **Bugster Dashboard & Web Application**. AI coding agents and developers should follow these guidelines to maintain a consistent, fast, and dense application experience.

For the marketing/landing page guidelines, see [LANDING_BRAND_GUIDELINES.md](./LANDING_BRAND_GUIDELINES.md).

## 1. Color Palette

The app utilizes a refined, modern palette that reduces eye strain while maintaining clear visual hierarchy. It avoids the legacy "bugster" hex codes.

### Backgrounds & Borders
- **Main App Background**: `bg-vanilla-100` (`#FAFAFA`) or `bg-vanilla-200` (`#F6F2EE`) for subtle contrast.
- **Containers/Cards**: `bg-white` for primary content areas, tables, and panels.
- **Borders**: Soft, consistent borders using `border-dark-900/10` or `border-dark-900/15`. Avoid harsh, solid black borders unless emphasizing a specific active state.

### Text & Accents
- **Primary Text**: `text-dark-900` (`#1E252C`) for headings and primary content.
- **Secondary Text**: `text-dark-600` (`#475569`) for metadata, timestamps, and secondary labels.
- **Primary Brand/Action**: `sky-500` (`#058BFF`) for primary buttons, active links, and prominent accents.
- **Status Accents**: 
  - *Destructive/Critical*: `text-red-500` / `bg-red-50`
  - *Success*: `text-green-600` / `bg-green-50`
  - *Warning*: `text-orange-500` / `bg-orange-50`

## 2. Typography System

We use two primary fonts mapped in Tailwind:

- **Monospace (`font-mono`)**: `Geist Mono`
  - **Usage**: Numeric data, IDs (like Session IDs), metric highlights, tags, and small uppercase labels (`uppercase tracking-wider text-xs`).
- **Sans-serif (`font-sans`)**: `Figtree`
  - **Usage**: Main body text, descriptions, table cell text, and standard readable content.

## 3. UI Components & Shapes

The application favors functional density and smooth performance over flashy elements.

### Layout & Spacing
- **Wrappers & Centering**: Root pages in the dashboard should use `mx-auto w-full` along with a standardized max-width of `max-w-[1400px]` to allow the UI to utilize large screens while preventing it from stretching infinitely on ultrawide monitors. Avoid clamping max widths too small (`max-w-5xl`, `max-w-4xl`) on data-dense pages.
- **Detail Pages**: Favor a clean two-column Flex layout (`flex-row`) for detail views. Typically, use `flex-[6]` on the left for the primary content (e.g., video player, timeline, logs) and `flex-[4]` on the right for metadata, context, and secondary actions.
- **Border Radii**: Use `rounded-xl` or `rounded-lg` for most cards and containers. Use fully rounded (`rounded-full`) for small badges.
- **Shadows**: Keep shadows minimal and soft. Use `shadow-sm` on white cards resting on vanilla backgrounds.
- **Structure**: Favor CSS Grids (`grid-cols-[...]`) to create highly scannable, table-like rows rather than standard flexbox lists. Table headers should use normal case or standard text styling, avoiding overly bold all-caps headers unless explicitly matching a legacy standard.

### Navigation & Filtering
- **Tabs**: For switching context within a section (e.g., Session, Console, Network), use clean border-bottom tabs with `font-mono text-xs font-medium uppercase tracking-wider`.
- **Filters & Dropdowns**: Prefer dropdown selectors with a `ChevronDown` over space-consuming segmented pills when horizontal real estate is valuable. Use standard popovers (`absolute bg-white border border-dark-900/10 rounded-lg shadow-lg z-50`).

### Performance & Transitions (The "Seemingly Fast" Rule)
- **Data Fetching**: Use React Query's `placeholderData: keepPreviousData` during pagination or filtering so the UI doesn't abruptly disappear.
- **Loading States**: 
  - **Avoid Spinners**: Do not use raw spinners (`<Loader2 />`) for initial full-page or section loads. 
  - **Use Skeletons**: Create custom skeleton loaders (e.g., matching table row heights and shapes with `animate-pulse` and `bg-gray-100`).
  - **Subtle Fetching**: When data is updating but layout is retained, apply a subtle transition to the container: `transition-opacity duration-200 ${isFetching ? 'opacity-50 pointer-events-none' : 'opacity-100'}`.

### Tags and Badges
- **Style**: Soft pastel backgrounds with slightly darker text. Often paired with tiny monochrome icons. Always prefer standard shared components (e.g., `SeverityBadge`, `TypeBadge`) over inline custom designs.
- **Examples**:
  - Regular badge: `px-2 py-0.5 text-[10px] font-mono font-semibold rounded-lg bg-gray-200 text-dark-600/70 uppercase tracking-wider`
  - Status badge: `px-2.5 py-1 text-[10px] font-mono font-bold rounded-lg bg-red-50 text-red-600 border border-red-200`

### Buttons & Actions
- **Primary Actions**: Solid backgrounds (`bg-sky-500 text-white`) with subtle hover states and slight `shadow-sm`.
- **Secondary Actions**: Transparent backgrounds with borders (`border border-dark-900/10 hover:bg-vanilla-100`).
- **Feedback Buttons**: Use muted hover states (e.g., `hover:bg-vanilla-100/50`) rather than drastic color shifts.
- **List / Row Hovers**: Avoid brand-colored (e.g., blue/sky) hover states on general interactive elements or list rows. Use neutral hovers (`hover:bg-vanilla-200/50` or `hover:bg-vanilla-100`) to keep the UI calm.

## 4. Interaction Principles
- **No jarring layout shifts**: Maintain element dimensions during async actions.
- **Density**: Ensure lists and tables fit a reasonable amount of data on screen without feeling cramped. Use `text-sm` or `text-xs` for table contents.
- **Hover Reveal**: Hide secondary actions (like edit/delete icons) by default, revealing them on parent `group-hover` to reduce visual clutter.