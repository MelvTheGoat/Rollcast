import { useState } from "react";
import { Chart } from "../charts.tsx";
import { count, fullDate, moneyFormat, stepDate } from "../format.ts";
import { Scroll } from "../Scroll.tsx";
import { Term } from "../Term.tsx";
import { METHODS, NAMES, TARGETS, type Past, type Pool, type Saved, type SavedForecast, type Target } from "./data.ts";
import { Hero } from "./Hero.tsx";

const HORIZONS = [1, 3, 6, 12];
const usd = moneyFormat("USD");
const month = (text: string): string => stepDate(`${text}-01`, "month");
const format = (target: Target) => (target === "defaults" ? count : usd);

export function PoolPage({ pool }: { pool: Pool }) {
  const [target, setTarget] = useState<Target>("net_losses");
  const past = pool.test[target];
  const lateMonths = pool.months.flatMap((name, i) => {
    const value = pool.late_60_percent[i];
    return typeof value === "number" ? [{ name, value }] : [];
  });
  return (
    <>
      <Hero title={pool.name}>
        <p>
          {pool.lender}, {count(pool.loans_at_start)} loans in the public files, from {month(pool.months[0] ?? "")} to{" "}
          {month(pool.months.at(-1) ?? "")}. Money owed in the last month: {usd(pool.balance.at(-1) ?? 0)}.{" "}
          <a href={`https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=${pool.cik}`}>Files at the SEC</a>
        </p>
      </Hero>
      <div className="sheet">
        <section aria-labelledby="saved">
          <h2 id="saved">Saved forecasts</h2>
          {pool.saved_forecasts.length === 0 && <p>There are no saved forecasts. This pool ended before we started.</p>}
          {pool.saved_forecasts.map((entry, i) => (
            <details key={entry.made_on} open={i === 0}>
              <summary>
                Made on {fullDate(entry.made_on)} with data to {month(entry.data_to)}
              </summary>
              <SavedTable entry={entry} />
            </details>
          ))}
        </section>
        {past.actual.length > 0 && (
          <section aria-labelledby="test">
            <h2 id="test">Test on past months</h2>
            <p>
              Each point is a total for {pool.test.horizon_in_months} months, forecast with only the data that was known when
              the first month began.
            </p>
            <div className="tabs" role="group" aria-label="What to show">
              {TARGETS.map((name) => (
                <button
                  key={name}
                  type="button"
                  aria-pressed={target === name}
                  onClick={() => {
                    setTarget(name);
                  }}
                >
                  {NAMES[name]}
                </button>
              ))}
            </div>
            <PastChart past={past} target={target} />
          </section>
        )}
        {lateMonths.length > 0 && (
          <section aria-labelledby="late">
            <h2 id="late">Late loans</h2>
            <Chart
              title="Loans 60 or more days late, for each 100 open loans"
              labels={lateMonths.map(({ name }) => month(name))}
              series={[{ name: "60 or more days late", color: 1, values: lateMonths.map(({ value }) => value) }]}
              kind="line"
              format={(value) => `${value.toFixed(value < 10 ? 1 : 0)}%`}
            />
          </section>
        )}
        <p>
          <a href={`./track-record/pools/${pool.cik}.json`}>All numbers of this page as a JSON file</a>
        </p>
      </div>
    </>
  );
}

function PastChart({ past, target }: { past: Past; target: Target }) {
  const show = format(target);
  const simple = past.simple_method;
  return (
    <Chart
      title={`${NAMES[target]}, by the first month of the forecast`}
      labels={past.first_month.map(month)}
      series={[
        { name: "forecast", color: 1, values: past.forecast, low: past.low, high: past.high },
        { name: "what happened", color: 2, values: past.actual },
        ...(simple.every((value) => value !== null)
          ? [{ name: "simple method", color: 3 as const, values: simple }]
          : []),
      ]}
      kind="line"
      format={show}
    />
  );
}

function SavedTable({ entry }: { entry: SavedForecast }) {
  return (
    <>
      <Scroll label={`Forecasts of ${fullDate(entry.made_on)}`}>
        <table className="saved" role="table">
          <thead role="rowgroup">
            <tr role="row">
              <th role="columnheader" scope="col">Total from {month(entry.first_month)}</th>
              <th role="columnheader" scope="col" className="number">
                Forecast
              </th>
              <th role="columnheader" scope="col" className="number">
                <Term of="Range">Likely range</Term>
              </th>
              <th role="columnheader" scope="col" className="number">
                What happened
              </th>
              <th role="columnheader" scope="col" className="number">
                Our error
              </th>
              <th role="columnheader" scope="col" className="number">
                Simple method
              </th>
              <th role="columnheader" scope="col" className="number">
                Its error
              </th>
            </tr>
          </thead>
          <tbody role="rowgroup">
            {TARGETS.flatMap((target) =>
              HORIZONS.map((horizon, i) => (
                <SavedRow key={`${target} ${horizon}`} saved={entry[target]} target={target} horizon={horizon} place={i} />
              )),
            )}
          </tbody>
        </table>
      </Scroll>
      <p>
        {TARGETS.map((target) => `${NAMES[target]}: ${methods(entry[target])}`).join(". ")}.
      </p>
    </>
  );
}

const methods = (saved: Saved): string =>
  `forecast with ${METHODS[saved.method] ?? saved.method}, compared with ${METHODS[saved.simple_method] ?? saved.simple_method}`;

function SavedRow({ saved, target, horizon, place }: { saved: Saved; target: Target; horizon: number; place: number }) {
  const show = format(target);
  const [forecast, simple, actual] = [saved.forecast[place] ?? 0, saved.simple_forecast[place] ?? 0, saved.actual[place]];
  const range = saved.range[place];
  const isKnown = typeof actual === "number";
  return (
    <tr role="row">
      <th role="rowheader" scope="row">
        {NAMES[target]}, {horizon === 1 ? "1 month" : `${horizon} months`}
      </th>
      <td role="cell" className="number">{show(forecast)}</td>
      <td role="cell" className="number">{range && `${show(range[0])} to ${show(range[1])}`}</td>
      <td role="cell" className="number">{isKnown ? show(actual) : "not known yet"}</td>
      <td role="cell" className="number">{isKnown && show(forecast - actual)}</td>
      <td role="cell" className="number">{show(simple)}</td>
      <td role="cell" className="number">{isKnown && show(simple - actual)}</td>
    </tr>
  );
}
