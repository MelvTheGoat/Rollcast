import type { ReactNode } from "react";

/** The dark top of a page of the track record, with links to the other ones. */
export function Hero({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="dark hero">
      <div>
        <nav aria-label="Track record">
          <a href="./track-record.html">All pools</a>
          <a href="./track-record.html?page=misses">Biggest misses</a>
          <a href="./track-record.html?page=status">Status</a>
        </nav>
        <h1>{title}</h1>
        {children}
      </div>
    </div>
  );
}
