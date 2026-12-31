import { useState, type ReactNode } from "react";

/** On a phone, a long part starts closed behind a button. Larger screens and paper always show all of it. */
export function Fold({ open: text, children }: { open: string | null; children: ReactNode }) {
  const [isOpen, setIsOpen] = useState(false);
  return (
    <div className={isOpen || text === null ? "fold" : "fold closed"}>
      {children}
      {!isOpen && text !== null && (
        <button
          type="button"
          className="phone-only"
          onClick={() => {
            setIsOpen(true);
          }}
        >
          {text}
        </button>
      )}
    </div>
  );
}
