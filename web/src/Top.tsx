import { CODE } from "./links.ts";

type Page = "tool" | "record";

/** The name and the links that are the same on every page. web/safety.html has a copy. */
export function Top({ here }: { here: Page }) {
  const link = (page: Page, address: string, name: string) => (
    <a href={address} aria-current={page === here ? "page" : undefined}>
      {name}
    </a>
  );
  return (
    <header className="dark">
      <a className="name" href="./">
        <img src="./icon.svg" alt="" width="28" height="28" />
        Rollcast
      </a>
      <nav aria-label="Pages">
        {link("tool", "./", "The tool")}
        {link("record", "./track-record.html", "Track record")}
        <a href="./safety.html">Is my file safe?</a>
        <a href={CODE}>Code</a>
      </nav>
    </header>
  );
}
