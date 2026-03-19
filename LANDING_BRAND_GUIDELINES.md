# Bugster Landing Page Brand Guidelines

This document outlines the UI/UX design language for the **Bugster Marketing/Landing Pages**. The landing page has a distinct, more expressive visual language compared to the core application, designed to capture attention and communicate the product's value dynamically.

For the application dashboard guidelines, see [APP_BRAND_GUIDELINES.md](./APP_BRAND_GUIDELINES.md).

## 1. Color Palette & Visuals

The landing page embraces high contrast, large imagery, and subtle textural details to feel modern and premium.

### Backgrounds & Texture
- **Noise Overlay**: A hallmark of the landing page is the continuous SVG noise overlay (`<NoiseOverlay />`) that gives a tactile, grainy feel to the backgrounds.
- **Base Backgrounds**: Usually very light (`bg-white`, `bg-vanilla-100`) or specific gradient/blur backdrops to make floating elements pop.
- **Accents**: Uses `sky-500` for key calls to action and bright highlights.

### Text Colors
- **Primary Headings**: `text-dark-900` for massive impact.
- **Subtitles**: `text-dark-600` for readable, softer paragraph text.

## 2. Typography System

The landing page utilizes typography to create scale and drama:

- **Massive Headings (`font-mono`)**: Main Hero text often uses `Geist Mono` at massive scales (`text-5xl lg:text-7xl font-bold tracking-tighter`). 
- **Body & Subtitles (`font-sans`)**: `Figtree` used for paragraphs, features, and explanatory text (`text-lg md:text-xl font-medium`).
- **Micro-Copy (`font-mono`)**: Small, uppercase, heavily tracked text for eyebrows (e.g., `uppercase tracking-widest text-[13px] text-dark-400`).

## 3. UI Components & Shapes

The shapes on the landing page are more exaggerated than the app.

### Shapes & Borders
- **Exaggerated Radii**: Use deep border radii like `rounded-[24px]` for large feature cards and visual containers to make them feel friendly and modern.
- **Floating Elements**: Cards and previews often use `border border-dark-900/10` paired with larger shadows (`shadow-xl`) to look elevated off the noisy background.
- **Glassmorphism**: Elements like floating toasts, monitoring badges, or headers often use `backdrop-blur-sm` and slightly translucent backgrounds.

### Animations (Framer Motion)
Animations are a core part of the landing page story:
- **Product Previews**: Use `framer-motion` to simulate complex product interactions (e.g., radars scanning, fake cursors moving, buttons clicking).
- **Reveal Animations**: Use subtle fade-ins (`initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }}`) when scrolling down the page.
- **Hover States**: Interactive elements like cards should tilt or translate slightly on hover (`hover:-translate-y-1 transition-transform`).

### Buttons
- **Hero CTA**: Large, bold buttons (`size="large" variant="accent"`) that draw immediate attention.
- **Secondary Links**: Subtle text links that reveal underlines or shift color on hover (`hover:text-sky-500 transition-colors`).

## 4. Layout Principles

- **Whitespace**: Generous vertical and horizontal padding (`pt-24 md:pt-40`, `gap-16`) to let elements breathe.
- **Center Alignment**: Key messaging sections (Hero, Pricing, FAQ) are heavily center-aligned for maximum readability.
- **Asymmetric Grids**: Feature sections often use bento-box style asymmetric grids to show off different product capabilities dynamically.
- **Bleeding Edges**: Illustrations and decorative background elements are allowed to bleed off the edges of the screen or be positioned absolutely behind the content.