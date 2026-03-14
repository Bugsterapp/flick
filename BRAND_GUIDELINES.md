# Brand Guidelines

This document outlines the UI/UX design language for Flicker. All AI coding agents and developers should follow these guidelines to maintain a consistent retro, minimalist, and flat-border design aesthetic across the application.

## 1. Color Palette

The color palette is defined in `frontend/tailwind.config.ts`. Always use these Tailwind classes instead of raw hex codes.

### Backgrounds & Borders
- **Main Background**: `bg-bugster-bg` (`#F5F3EF`) - The warm beige used for the main application background.
- **Containers**: `bg-[#FFF]` or `bg-gray-50` - Use pure white or light gray for cards, tables, and panels that sit on top of the main background.
- **Text & Borders**: `text-bugster-dark`, `border-bugster-dark` (`#1A1A1A`) - The primary color for text, borders, and icons.

### Brand & Accents
- **Primary Brand**: `bugster-blue` (`#186AFA`) - Used for primary actions, active states, and primary illustrations.
- **Secondary Highlight**: `bugster-yellow` (`#F6FFB0`) - Used for secondary highlights, tags, and soft hover states (e.g., `hover:bg-bugster-yellow/10` or `hover:bg-bugster-yellow/20`).
- **Accent Pink**: `bugster-pink` (`#FFB8D2`) - Used for specific tags (e.g., error/broken element).
- **Accent Purple**: `bugster-purple` (`#B28CFF`) - Used for specific tags (e.g., form abandonment).
- **Critical/Destructive**: `bugster-red` (`#FF6666`) - Used for critical errors, destructive actions (like Delete), and high-severity tags.

## 2. Typography System

We use two primary fonts, defined in `frontend/src/app/layout.tsx` and available via Tailwind classes.

- **Monospace (`font-mono`)**: `Geist Mono`
  - **Usage**: Headings, stat numbers, tab labels, tags/pills, table headers, and structural elements.
  - **Common Styling**: Often paired with `uppercase tracking-wider text-xs` for labels, or `font-semibold tracking-tight` for headings.
- **Sans-serif (`font-sans`)**: `Figtree`
  - **Usage**: Body text, descriptions, user journey steps, and general readable content.

## 3. UI Components & Shapes

The hallmark of this design system is the use of flat, geometric shapes with crisp, dark borders.

### Borders
- **Rule**: Always use the crisp, 1px dark border: `border border-bugster-dark`.
- **Avoid**: Never use soft gray borders (like `border-gray-200`) or standard rounded borders without the dark border, unless explicitly required for a specific, very subtle element.

### Shadows
- **Rule**: Use sharp, solid shadows for active or highly prominent elements: `shadow-[2px_2px_0px_0px_#1A1A1A]`.
- **Avoid**: Avoid soft, blurred drop shadows (like `shadow-sm`, `shadow-md`, `shadow-lg`) for major layout elements, though `shadow-sm` can be used sparingly if it doesn't conflict with the flat aesthetic.

### Tags and Pills
- **Style**: Fully rounded (`rounded-full`), dark border (`border border-bugster-dark`), uppercase mono text (`font-mono uppercase tracking-wider text-[10px]`), and a soft pastel background color.
- **Example**:
  ```tsx
  <span className="inline-flex items-center px-2.5 py-0.5 rounded-full border border-bugster-dark bg-bugster-yellow text-bugster-dark text-[10px] font-mono font-medium uppercase tracking-wider whitespace-nowrap">
    Medium
  </span>
  ```

### Buttons
- **Style**: Flat design, dark borders, and slightly rounded corners (`rounded`).
- **Hover States**: Typically use a soft highlight like `hover:bg-bugster-yellow/20` instead of standard gray hovers.
- **Example (Secondary/Action)**:
  ```tsx
  <button className="inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium border border-bugster-dark rounded hover:bg-bugster-yellow/20 transition-colors text-bugster-dark">
    Action
  </button>
  ```
- **Example (Primary)**:
  ```tsx
  <button className="inline-flex items-center gap-2 px-5 py-2.5 bg-bugster-blue text-white text-sm font-semibold rounded hover:bg-blue-700 transition-colors border border-transparent">
    Primary Action
  </button>
  ```

### Inputs & Selects
- **Style**: Flat containers with dark borders. Selects should use `appearance-none` with a custom chevron icon to maintain the minimal style.
- **Example**:
  ```tsx
  <select className="appearance-none px-3 pr-8 py-1.5 border border-bugster-dark rounded bg-[#FFF] text-sm text-bugster-dark outline-none focus:ring-2 focus:ring-bugster-blue font-medium">
    <option>Option</option>
  </select>
  ```

## 4. Layout Principles

- **Dense, Scannable Structures**: Favor table-like structures with explicit grids (e.g., `grid-cols-[1fr_200px_150px_auto]`) over disparate cards.
- **Cognitive Load Reduction**: Information should be modular and tabbed where possible, rather than using long, scrolling lists of dense information.
- **Spacing**: Use consistent spacing (`gap-4`, `p-4`, `p-6`) to create clear visual hierarchy within the bordered containers.