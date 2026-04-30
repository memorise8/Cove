import { useState, useEffect } from "react";

export function useTheme() {
  const [dark, setDark] = useState(() => localStorage.getItem("nas_theme") !== "light");
  useEffect(() => {
    document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
    localStorage.setItem("nas_theme", dark ? "dark" : "light");
  }, [dark]);
  return { dark, toggle: () => setDark((d) => !d) };
}
