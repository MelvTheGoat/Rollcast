// The public pages with every forecast for car loan pools and what happened.

import { useEffect, useState, type ReactNode } from "react";
import { CODE } from "../links.ts";
import { load, type Index, type Misses, type Pool, type Status, type Summary } from "./data.ts";
import { MissesPage } from "./MissesPage.tsx";
import { Overview } from "./Overview.tsx";
import { PoolPage } from "./PoolPage.tsx";
import { StatusPage } from "./StatusPage.tsx";

/** The page that the address asks for: all pools, one pool, or the biggest misses. */
export function TrackRecord({ query }: { query: string }) {
  const wanted = new URLSearchParams(query);
  const pool = /^\d+$/.exec(wanted.get("pool") ?? "")?.[0];
  return (
    <>
      <header>
        <p className="name">
          <a href="./">Rollcast</a>
        </p>
        <nav aria-label="Pages">
          <a href="./track-record.html">All pools</a>
          <a href="./track-record.html?page=misses">Biggest misses</a>
          <a href="./track-record.html?page=status">Status</a>
          <a href={CODE}>Code and docs</a>
        </nav>
      </header>
      <main>
        {pool ? (
          <Loaded files={[`pools/${pool}.json`]}>{([found]) => <PoolPage pool={found as Pool} />}</Loaded>
        ) : wanted.get("page") === "misses" ? (
          <Loaded files={["misses.json"]}>{([found]) => <MissesPage misses={found as Misses} />}</Loaded>
        ) : wanted.get("page") === "status" ? (
          <Loaded files={["status.json"]}>{([found]) => <StatusPage status={found as Status} />}</Loaded>
        ) : (
          <Loaded files={["summary.json", "pools/index.json"]}>
            {([summary, index]) => <Overview summary={summary as Summary} index={index as Index} />}
          </Loaded>
        )}
      </main>
      <footer>
        <p>
          These are statistics about public loan pools, not investment, legal or accounting advice. The numbers come from
          files that the lenders send to the SEC. They say nothing about how good or fair a lender is.
        </p>
        <p>
          <a href={`${CODE}/blob/main/docs/track-record.md`}>How this works, and how to check that no forecast was changed</a>
        </p>
      </footer>
    </>
  );
}

function Loaded({ files, children }: { files: string[]; children: (found: unknown[]) => ReactNode }) {
  const [found, setFound] = useState<unknown[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const names = files.join(" ");
  useEffect(() => {
    let isOpen = true;
    Promise.all(names.split(" ").map((name) => load<unknown>(name)))
      .then((all) => {
        if (isOpen) setFound(all);
      })
      .catch(() => {
        if (isOpen) setError("This page could not be loaded. The pool may not exist, or there is no internet.");
      });
    return () => {
      isOpen = false;
    };
  }, [names]);
  if (error)
    return (
      <>
        <h1>Track record</h1>
        <p role="alert">
          {error} <a href="./track-record.html">See all pools</a>
        </p>
      </>
    );
  return found ? children(found) : <p role="status">Loading …</p>;
}
