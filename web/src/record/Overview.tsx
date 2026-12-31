import { useState } from "react";
import { Fold } from "../Fold.tsx";
import { count, fullDate, moneyFormat, stepDate } from "../format.ts";
import { Scroll } from "../Scroll.tsx";
import { Term } from "../Term.tsx";
import { METHODS, NAMES, TARGETS, type Index, type PoolState, type Quality, type Summary } from "./data.ts";
import { Hero } from "./Hero.tsx";

const usd = moneyFormat("USD");
const STATES: Record<PoolState | "all", string> = {
  live: "Running",
  ended: "Ended or almost paid off",
  "left out": "Left out",
  all: "All",
};

export function Overview({ summary, index }: { summary: Summary; index: Index }) {
  const [state, setState] = useState<PoolState | "all">("live");
  const [lender, setLender] = useState("");
  const lenders = [...new Set(index.pools.map((pool) => pool.lender))].sort();
  const shown = index.pools.filter(
    (pool) => (state === "all" || pool.state === state) && (lender === "" || pool.lender === lender),
  );
  const from = stepDate(`${index.forecast_first_month}-01`, "month");
  return (
    <>
      <Hero title="Forecasts for every public US car loan pool">
        <p>
          We save each forecast before the results are known and never change it. When the real numbers arrive, they are shown
          next to it, also when the forecast was wrong. The newest forecasts are from {fullDate(index.forecasts_made_on)} and
          cover {count(summary.live_pools)} pools.
        </p>
      </Hero>
      <div className="sheet">
        <section aria-labelledby="quality">
          <h2 id="quality">How good the forecasts are</h2>
          {summary.saved.length > 0 ? (
            <>
              <h3>Saved forecasts so far</h3>
              <QualityTable rows={summary.saved} simple={summary.simple_method} label="Saved forecasts so far" />
            </>
          ) : (
            <p className="note">
              No saved forecast has a result yet. The first files with results come about two weeks after the month ends.
            </p>
          )}
          <h3>Test on past months</h3>
          <p>
            The model forecast past months with only the data that was known then. This is weaker proof than saved forecasts.
          </p>
          <QualityTable rows={summary.test} simple={summary.simple_method} label="Test on past months" />
          <p>
            The error is the sum of all errors for each 100 of the real total. The simple method is{" "}
            {METHODS[summary.simple_method]}: it moves the pool forward with its average <Term of="Roll rate">roll rates</Term>{" "}
            of the last three months. The range should hold 80% of the results.
          </p>
        </section>
        <section aria-labelledby="pools">
          <h2 id="pools">Pools</h2>
          <div className="fields">
            <label>
              State
              <select
                value={state}
                onChange={(event) => {
                  setState(event.target.value as PoolState | "all");
                }}
              >
                {Object.entries(STATES).map(([key, name]) => (
                  <option key={key} value={key}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Lender
              <select
                value={lender}
                onChange={(event) => {
                  setLender(event.target.value);
                }}
              >
                <option value="">All lenders</option>
                {lenders.map((name) => (
                  <option key={name}>{name}</option>
                ))}
              </select>
            </label>
          </div>
          <p role="status">
            {count(shown.length)} of {count(index.pools.length)} pools. Forecasts are totals for the 12 months from {from}.
          </p>
          <Fold key={`${state} ${lender}`} open={shown.length > 15 ? `Show all ${count(shown.length)} pools` : null}>
            <Scroll label="List of pools">
              <table className="long-names pools" role="table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader" scope="col">Pool</th>
                    <th role="columnheader" scope="col" className="number">
                      Money owed
                    </th>
                    {TARGETS.map((target) => (
                      <th role="columnheader" scope="col" className="number" key={target}>
                        {NAMES[target]}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {shown.map((pool) => (
                    <tr role="row" key={pool.cik}>
                      <th role="rowheader" scope="row">
                        {pool.state === "left out" ? pool.name : <a href={`./track-record.html?pool=${pool.cik}`}>{pool.name}</a>}
                        {pool.reasons && <small>Left out: {pool.reasons.join(", ")}</small>}
                      </th>
                      <td role="cell" className="number">{pool.balance === undefined ? "" : usd(pool.balance, true)}</td>
                      {TARGETS.map((target) => {
                        const found = pool[target];
                        const show = (value: number): string => (target === "defaults" ? count(value) : usd(value, true));
                        return (
                          <td role="cell" className="number" key={target}>
                            {found && show(found.forecast)}
                            {found?.range && (
                              <small>
                                {show(found.range[0])} to {show(found.range[1])}
                              </small>
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </Scroll>
          </Fold>
        </section>
        <section aria-labelledby="files">
          <h2 id="files">Use the numbers yourself</h2>
          <p>Everything on these pages comes from plain JSON files. You need no key and no account.</p>
          <ul>
            <li>
              <a href="./track-record/pools/index.json">All pools</a>
            </li>
            <li>
              <a href="./track-record/summary.json">How good the forecasts are</a>
            </li>
            <li>
              <a href="./track-record/misses.json">Biggest misses</a>
            </li>
            {summary.days.map((day) => (
              <li key={day}>
                Forecasts of {fullDate(day)}: <a href={`./track-record/forecasts/${day}.json`}>forecasts</a> and{" "}
                <a href={`./track-record/scores/${day}.json`}>results</a>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </>
  );
}

function QualityTable({ rows, simple, label }: { rows: Quality[]; simple: string; label: string }) {
  return (
    <Scroll label={label}>
      <table>
        <thead>
          <tr>
            <th scope="col">Total of the next</th>
            <th scope="col" className="number">
              Forecasts
            </th>
            <th scope="col" className="number">
              Our error
            </th>
            <th scope="col" className="number">
              Error of {METHODS[simple]}
            </th>
            <th scope="col" className="number">
              Results inside the range
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={`${row.target} ${row.horizon_in_months}`}>
              <th scope="row">
                {NAMES[row.target]}, {row.horizon_in_months === 1 ? "1 month" : `${row.horizon_in_months} months`}
              </th>
              <td className="number">{count(row.forecasts)}</td>
              <td className="number">{row.error_percent.toFixed(1)}%</td>
              <td className="number">{row.simple_error_percent.toFixed(1)}%</td>
              <td className="number">{row.inside_range_percent === null ? "" : `${row.inside_range_percent.toFixed(0)}%`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Scroll>
  );
}
