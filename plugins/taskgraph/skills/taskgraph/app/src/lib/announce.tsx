import { createContext, useCallback, useContext, useState, type ReactNode } from "react";

type Announce = (text: string) => void;

const AnnounceContext = createContext<Announce>(() => {});

export const useAnnounce = () => useContext(AnnounceContext);

// One polite live region for the whole page. Clearing it first makes a repeated text speak again.
export function AnnounceProvider({ children }: { children: ReactNode }) {
  const [text, setText] = useState("");
  const announce = useCallback((next: string) => {
    setText("");
    setTimeout(() => setText(next), 50);
  }, []);
  return (
    <AnnounceContext.Provider value={announce}>
      {children}
      <div className="sr" role="status" aria-live="polite">
        {text}
      </div>
    </AnnounceContext.Provider>
  );
}
