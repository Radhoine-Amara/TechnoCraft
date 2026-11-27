import { useCallback, useEffect, useState } from "react";

// Sidebar open/closed. On wide screens (>= lg) the sidebar sits beside the page and the choice is
// saved; on narrow screens it opens as an overlay and starts closed.
export const SIDEBAR_STORAGE_KEY = "satim-sidebar";
const WIDE_QUERY = "(min-width: 1024px)";

export function isWideScreen() {
  return window.matchMedia?.(WIDE_QUERY).matches ?? true;
}

function initialOpen() {
  if (!isWideScreen()) return false;
  try {
    const saved = localStorage.getItem(SIDEBAR_STORAGE_KEY);
    if (saved === "open" || saved === "closed") return saved === "open";
  } catch {
    // storage blocked (private mode): default to open
  }
  return true;
}

export function useSidebar() {
  const [open, setOpen] = useState(initialOpen);

  useEffect(() => {
    if (!isWideScreen()) return; // the overlay state on small screens is not a preference
    try {
      localStorage.setItem(SIDEBAR_STORAGE_KEY, open ? "open" : "closed");
    } catch {
      // the choice then lasts for this page only
    }
  }, [open]);

  const toggle = useCallback(() => setOpen((o) => !o), []);
  const close = useCallback(() => setOpen(false), []);
  return { open, toggle, close };
}
