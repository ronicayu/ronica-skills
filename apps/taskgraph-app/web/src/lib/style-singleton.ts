import { useEffect } from "react";

// Stands in for the package `react-style-singleton` (see vite.config.ts). Radix locks the scroll behind a menu or a sheet with it.
// The package writes a <style> element, which the page's CSP blocks. A constructed style sheet is allowed.
export function styleSingleton() {
  const users = new Map<string, { sheet: CSSStyleSheet; count: number }>();
  return function Sheet({ styles }: { styles: string; dynamic?: boolean }) {
    useEffect(() => {
      let entry = users.get(styles);
      if (!entry) {
        const sheet = new CSSStyleSheet();
        sheet.replaceSync(styles);
        document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
        users.set(styles, (entry = { sheet, count: 0 }));
      }
      const mine = entry;
      mine.count++;
      return () => {
        if (--mine.count) return;
        users.delete(styles);
        document.adoptedStyleSheets = document.adoptedStyleSheets.filter((x) => x !== mine.sheet);
      };
    }, [styles]);
    return null;
  };
}
