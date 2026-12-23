// A finance or model word that shows its meaning when it is tapped.

import { useId, type ReactNode } from "react";
import glossary from "../../docs/glossary.md?raw";

/** The meanings, taken from the same page as the glossary in the docs. */
const meanings = new Map(
  glossary
    .split(/^## /m)
    .slice(1)
    .map((part) => {
      const [name = "", ...lines] = part.split("\n");
      return [name.trim().toLowerCase(), lines.join(" ").trim()];
    }),
);

export function Term({ of, children }: { of: string; children?: ReactNode }) {
  const id = useId();
  const meaning = meanings.get(of.toLowerCase());
  if (!meaning) throw new Error(`"${of}" is not in the glossary`);
  return (
    <>
      <button type="button" className="term" popoverTarget={id}>
        {children ?? of.toLowerCase()}
      </button>
      <span id={id} popover="auto" className="meaning" role="note">
        <strong>{of}</strong>
        <span>{meaning}</span>
      </span>
    </>
  );
}
