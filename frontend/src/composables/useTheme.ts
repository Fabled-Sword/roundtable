import { ref } from "vue";
import { writeText } from "../utils/localStore";

// Light/dark theme, applied via `data-theme` on <html>. The initial value is set
// by an inline script in index.html (no flash); this module keeps it reactive
// and persists explicit choices to localStorage (key shared with that script).
export type Theme = "light" | "dark";

const KEY = "rt_theme";

function current(): Theme {
  const t = document.documentElement.dataset.theme;
  return t === "light" ? "light" : "dark";
}

const theme = ref<Theme>(current());

function setTheme(value: Theme) {
  theme.value = value;
  document.documentElement.dataset.theme = value;
  // private mode / storage disabled — the in-memory choice still holds
  writeText(KEY, value);
}

function toggle() {
  setTheme(theme.value === "dark" ? "light" : "dark");
}

export function useTheme() {
  return { theme, setTheme, toggle };
}
