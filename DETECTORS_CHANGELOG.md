## Detectors in details



### Script for Debugging 

```bash
export POSTHOG_API_KEY=phx_7ihhxvMdDsltgXp8DWlYIZYxXO4u0EvFpZDtpFAOtMH4B3x
export POSTHOG_HOST=https://us.posthog.com
export POSTHOG_PROJECT_ID=170048

uv run scripts/debug_pipeline.py 019ceae6-e5cc-773f-b18e-00cc37235556
```
## Deterministic Engine changelog

### Deterministic Engine v.0.3 [03-15-2026]
Session: `019ceae6-e5cc-773f-b18e-00cc37235556` (long session, bugster.dev)
6 findings reported, 2 clear false positives, 1 questionable, 1 uncertain, 2 real.

**Findings evaluated:**
1. sequential_request_chain | 2219ms | MEDIUM - **Questionable.** Chain of Next.js JS chunks (`_next/static/chunks/...`). These load sequentially by design (dynamic imports = dependency chain). Browser can't parallelize them.
2. redirect_chain | HIGH | 4 redirects (tests -> settings -> settings/info -> settings/credentials) - **False positive.** Intentional SPA tab routing. First hop is sibling (tests -> settings), rest is nesting. Our `_is_nesting_pattern` missed it because the first transition isn't a prefix.
3. rapid_same_url_reload | 995ms | MEDIUM - **Uncertain.** Close to boundary. Could be legitimate state-driven refetch or actual double-load bug.
4. url_loop | HIGH (tests -> tests/{uuid} -> tests) - **False positive.** Classic list -> detail -> back navigation. The middle URL is a child route of the list page.
5. slow_blocking_request | 5920ms | HIGH - **Real.** Consistent across sessions. 5.9s API call to api.bugster.app.
6. scroll_not_reset_after_navigation | MEDIUM (.../tests/new) - **Possibly real.** Worth verifying in replay.

**Fixes applied:**
- `url_loop`: Now skips drill-down navigation (A -> A/{id} -> A) where the middle URL is a child route of A.
- `redirect_chain`: Replaced `_is_nesting_pattern` with `_is_spa_routing_pattern` that detects sibling + nesting tab routing (e.g., tests -> settings -> settings/info). Checks if each transition is either nesting (prefix) or sibling (same parent path).
- `sequential_request_chain`: Now skips chains where all URLs are framework JS/CSS chunks (`_next/static/`, `.chunk.js`, `.module.css`, etc.) since these are dependency chains by design.

**Precision improvement:** From ~33% (2/6 real) to targeting ~80%+ after fixes.

### Deterministic Engine v.0.2 [03-14-2026]
Bugs en segunda revision
1. serial_request_chain | 707ms | MEDIUM
> 3 sequential requests to app.bugster.dev forming a 707ms serial chain
> URL: https://app.bugster.dev/images/Bugster-Logo.svg
Real. 707ms of serialized asset loading on the primary domain during initial page load is noticeable. The logo SVG and likely other static assets are being fetched sequentially instead of in parallel. This is above the 500ms threshold and happens at 18:27:30, which is right at session start — the user is waiting for the page to render.
2. third_party_blocking | 6140ms | HIGH
> Third-party request to api.bugster.app blocked for 6140ms
> URL: https://api.bugster.app/api/v1/projects/boveda_suenios_web-1770535560/apps
Real and significant. 6.1 seconds on an API call to api.bugster.app is a serious issue. A few observations:
api.bugster.app is flagged as "third-party" because it's a different domain than the primary (app.bugster.dev), but it's actually the app's own backend API — not a real third-party. The detector classified it as third-party because its domain differs from the most-frequent domain in network requests.
Regardless of classification, 6.1 seconds for an API call that fetches project data is a real performance problem the user experienced during page load.
The severity (HIGH) is appropriate — this blocks the UI from rendering meaningful content.
One refinement to consider for the future: The third_party_blocking signal name is misleading here since api.bugster.app is a first-party API on a different subdomain. You could add logic to treat domains that share the same root (e.g., bugster.dev and bugster.app) as first-party — or rename the signal to something like slow_blocking_request that's domain-agnostic.
Summary
Both findings are actionable, with the 6.1s API call being the more impactful one. Precision is holding at 100% across two sessions now — 4 real findings out of 4 reported.

### Deterministic Engine v.0.1 [03-14-2026]
Bugs en primera versión
waterfall_delay
waterfall_delay | slow_total_waterfall | MEDIUM
> Total network waterfall spans 1485347ms across 275 requests
Falso positivo. 1,485,347ms = ~24.7 minutos. Esto no es un "waterfall" — es simplemente el span total de todas las requests durante toda la sesión de 2,154 segundos (~36 min). Cualquier sesión larga con actividad de red va a triggerear esto. El detector calcula last_request_end - first_request_start, que en una sesión larga siempre será enorme.
Veamos el threshold del detector:
Confirmado. El threshold es solo 5,000ms (_WATERFALL_TOTAL_THRESHOLD_MS), y compara first request vs last request de TODA la sesión. Este detector necesita ser scoped por página/navegación, no global.

waterfall_delay | serial_request_chain | MEDIUM
> 3 sequential requests to app.bugster.dev forming a 6ms serial chain
Falso positivo. Una cadena serial de 6ms es insignificante — no impacta la experiencia del usuario. El detector solo requiere 3 requests en cadena sin importar cuánto demoren en total. Un chain de 6ms es comportamiento normal (prefetch de assets estáticos).
El detector no tiene un threshold de duración total mínima para la cadena. Detecta "3 requests seguidas" sin importar si son 6ms o 6 segundos.

Asset Loading
3 y 4. asset_loading | failed_image_load | MEDIUM
> Failed to load image: https://alb.reddit.com/rp.gif (status 0)
Tienes razón, es un falso positivo. alb.reddit.com/rp.gif es el tracking pixel de Reddit Ads. Status 0 significa que fue bloqueado por un ad blocker o CORS, no que la imagen esté rota. Esto no es un bug de la aplicación — es infraestructura de third-party advertising que el usuario ni ve.
El detector debería filtrar dominios de tracking/analytics conocidos o al menos URLs de tipo tracking pixel.

Redirect Routing
5. redirect_routing | rapid_same_url_reload | MEDIUM
> Same page loaded twice within 43ms: .../tests
Probablemente falso positivo. 43ms entre dos cargas de la misma URL es comportamiento típico de frameworks SPA como Next.js — puede ser un soft navigation seguido de un re-render, un router.replace(), o React strict mode en dev. No es un "redirect" real visible al usuario.
6. redirect_routing | redirect_chain | HIGH
> 3 redirects: /revenue-os -> /revenue-os/settings -> /revenue-os/settings/info
Posiblemente real, pero severity inflada. Esto parece un redirect de routing legítimo: el usuario navega a /revenue-os y la app lo redirige a una sub-ruta default (settings/info). Esto es un patrón de UX intencional (redirect a default tab), no un bug. Podría ser un finding válido si fuera un loop, pero es una cadena lineal de 3 hops, cada uno a una URL distinta.
Scroll Position
7. scroll_position | scroll_not_reset_after_navigation | MEDIUM
> Page did not scroll to top after navigation, user sees middle of page
Potencialmente real. Este es el tipo de bug que el pipeline debería encontrar — después de navegar a una nueva página, el scroll no se resetea a top y el usuario ve el medio de la página. En Next.js esto puede pasar si no se configura scrollRestoration. Sin embargo, necesitaríamos más contexto (en qué URL ocurrió) para confirmar si es intencional (ej: tabs dentro de una página) o un bug real.