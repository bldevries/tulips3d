/** Generic hover tooltip ("info float-over") - Ben: "info float-overs (when
 * the mouse is over the option or the graphs for a bit) that gives one or
 * two sentences explaining what the option or graph is." Any element can
 * opt in via a plain data-tooltip="..." HTML attribute (see index.html,
 * attached to checkbox/select/button rows in the sidebars and to each of
 * the four sidebar diagram sections) - initTooltips() wires up a SINGLE
 * shared bubble element (not one per tooltip target) and attaches
 * delayed show/hide listeners to every matching element once, at startup.
 *
 * A native `title` attribute already does roughly this, but its styling,
 * placement and show delay are entirely OS-controlled (usually a plain
 * light-on-dark OS box that clashes with this app's own dark theme) - this
 * renders one app-styled bubble instead, positioned to always stay inside
 * the viewport regardless of where in either sidebar the target sits. */
const SHOW_DELAY_MS = 500;
const VIEWPORT_MARGIN = 8;
const GAP_FROM_TARGET = 8;

let bubble = null;
let showTimer = null;

function ensureBubble() {
  if (bubble) return bubble;
  bubble = document.createElement("div");
  bubble.className = "tooltip-bubble";
  document.body.appendChild(bubble);
  return bubble;
}

function show(el) {
  const text = el.dataset.tooltip;
  if (!text) return;
  const b = ensureBubble();
  b.textContent = text;
  // Measure off-screen (visibility:hidden still takes layout space) before
  // picking a final position, since that depends on the bubble's own size.
  b.style.display = "block";
  b.style.visibility = "hidden";
  b.style.left = "0px";
  b.style.top = "0px";

  const r = el.getBoundingClientRect();
  const bw = b.offsetWidth, bh = b.offsetHeight;

  // Prefer directly above the target; fall back to below it if there's not
  // enough room (e.g. a row near the very top of a scrolled sidebar).
  let top = r.top - bh - GAP_FROM_TARGET;
  if (top < VIEWPORT_MARGIN) top = r.bottom + GAP_FROM_TARGET;
  top = Math.min(top, window.innerHeight - bh - VIEWPORT_MARGIN);

  let left = r.left;
  left = Math.min(Math.max(left, VIEWPORT_MARGIN), window.innerWidth - bw - VIEWPORT_MARGIN);

  b.style.top = `${top}px`;
  b.style.left = `${left}px`;
  b.style.visibility = "visible";
}

function hide() {
  clearTimeout(showTimer);
  if (bubble) bubble.style.display = "none";
}

/** Call once at startup. Every element already in the DOM (even if
 * currently hidden behind a "hidden" class, e.g. the binary-only controls
 * or the per-dataset diagram sections) gets wired up immediately - no need
 * to re-run this when those sections are later shown/hidden, since that
 * only toggles CSS display, never removes/recreates the elements. */
export function initTooltips(root = document) {
  root.querySelectorAll("[data-tooltip]").forEach((el) => {
    el.addEventListener("mouseenter", () => {
      clearTimeout(showTimer);
      showTimer = setTimeout(() => show(el), SHOW_DELAY_MS);
    });
    el.addEventListener("mouseleave", hide);
    // A click (e.g. toggling a checkbox) shouldn't leave a stale bubble
    // hanging around describing the option's pre-click state.
    el.addEventListener("mousedown", hide);
  });
}
