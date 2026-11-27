import { useCallback, useEffect, useState } from "react";

// Light/dark theme. The value lives on <html data-theme="..."> (see index.css); index.html sets it
// before the first paint, from the saved choice or the system preference, so there is no flash.
export const THEME_STORAGE_KEY = "satim-theme";
const THEMES = new Set(["light", "dark"]);

function systemTheme() {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function currentTheme() {
  const attr = document.documentElement.dataset.theme;
  if (THEMES.has(attr)) return attr;
  try {
    const saved = localStorage.getItem(THEME_STORAGE_KEY);
    if (THEMES.has(saved)) return saved;
  } catch {
    // storage blocked (private mode): fall back to the system preference
  }
  return systemTheme();
}

export function useTheme() {
  const [theme, setTheme] = useState(currentTheme);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // the choice then lasts for this page only
    }
  }, [theme]);

  const toggle = useCallback(() => setTheme((t) => (t === "dark" ? "light" : "dark")), []);
  return { theme, toggle };
}
