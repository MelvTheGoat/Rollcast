import { useEffect, useRef, useState } from "react";
import { Chart } from "../charts.tsx";
import type { ForecastStep, Result } from "../engine/forecast.ts";
import { percent } from "../engine/values.ts";
import type { Change, Settings } from "../engine/settings.ts";
import { count, fullDate, plural, stepDate, type Money } from "../format.ts";
import { Term } from "../Term.tsx";
import { Scroll } from "../Scroll.tsx";

const SLIDERS: { id: keyof Change; label: string; min: number; max: number; step: number; show: (value: number) => string }[] = [
  { id: "unemployment_change", label: "Unemployment", min: -2, max: 10, step: 0.25, show: (v) => `${v > 0 ? "+" : ""}${v} points` },
  { id: "recovery_change", label: "Recoveries", min: -1, max: 1, step: 0.05, show: (v) => `${v > 0 ? "+" : ""}${Math.round(v * 100)}%` },
  { id: "early_payoff_change", label: "Early payoff", min: -1, max: 2, step: 0.05, show: (v) => `${v > 0 ? "+" : ""}${Math.round(v * 100)}%` },
];
const GROUPS: Record<string, string> = { stage_1: "Stage 1", stage_2: "Stage 2", stage_3: "Stage 3", all: "All loans" };
const SHOWN = 10;

const total = (steps: ForecastStep[], pick: (step: ForecastStep) => number): number =>
  steps.reduce((sum, step) => sum + pick(step), 0);

interface Props {
  result: Result;
  settings: Settings;
  money: Money;
  onChange: (settings: Settings) => void;
}

export function ResultStep({ result, settings, money, onChange }: Props) {
  const [chosen, setChosen] = useState(result.scenarios[0]?.id ?? "");
  const { book, provision } = result;
  const step = book.time_step;
  const picked = result.scenarios.find(({ id }) => id === chosen) ?? result.scenarios[0];
  const scenario = settings.scenarios.find(({ id }) => id === picked?.id);
  if (!picked || !scenario) return null;
  const { steps } = picked;
  const labels = steps.map(({ date }) => stepDate(date, step));
  const span = plural(steps.length, step);
  const cash = steps[0]?.cash;
  const list = (pick: (one: ForecastStep) => number | null) => steps.map((one) => pick(one));

  return (
    <section aria-labelledby="result-title">
      <h2 id="result-title">6. The forecast</h2>
      <p>
        {plural(book.loans, "open loan")} with {money(book.balance)} owed on {fullDate(book.report_date)}
        {book.default_balance > 0 && `, and ${money(book.default_balance)} on loans already in default`}.
      </p>

      <div className="tabs" role="group" aria-label="Scenario">
        {result.scenarios.map(({ id }) => (
          <button
            key={id}
            type="button"
            aria-pressed={id === picked.id}
            onClick={() => {
              setChosen(id);
            }}
          >
            {settings.scenarios.find((one) => one.id === id)?.label ?? id}
          </button>
        ))}
      </div>
      <Sliders
        key={scenario.id}
        scenario={scenario}
        effect={settings.unemployment_effect}
        onChange={(change) => {
          onChange({ ...settings, scenarios: settings.scenarios.map((one) => (one.id === scenario.id ? { ...one, ...change } : one)) });
        }}
      />

      <dl className="tiles">
        <div>
          <dt>Cash next {step}</dt>
          <dd>{money(cash?.value ?? 0, true)}</dd>
          {typeof cash?.low === "number" && typeof cash.high === "number" && (
            <dd className="quiet">
              likely {money(cash.low, true)} to {money(cash.high, true)}
            </dd>
          )}
        </div>
        <div>
          <dt>Cash in {span}</dt>
          <dd>{money(total(steps, (s) => s.cash.value), true)}</dd>
        </div>
        <div>
          <dt>
            <Term of="Default">Defaults</Term> in {span}
          </dt>
          <dd>{money(total(steps, (s) => s.defaults.value), true)}</dd>
          <dd className="quiet">about {plural(Math.round(total(steps, (s) => s.default_count)), "loan")}</dd>
        </div>
        <div>
          <dt>
            <Term of="Net loss">Net loss</Term> in {span}
          </dt>
          <dd>{money(total(steps, (s) => s.net_loss.value), true)}</dd>
        </div>
      </dl>

      <Chart
        title={`Cash expected each ${step}`}
        labels={labels}
        kind="line"
        format={money}
        series={[
          {
            name: "Cash",
            color: 1,
            values: steps.map((s) => s.cash.value),
            low: list((s) => s.cash.low),
            high: list((s) => s.cash.high),
          },
        ]}
      />
      <Chart
        title={`Defaults and recoveries each ${step}`}
        labels={labels}
        kind="column"
        format={money}
        series={[
          { name: "Defaults", color: 1, values: steps.map((s) => s.defaults.value) },
          { name: "Recoveries", color: 2, values: steps.map((s) => s.recoveries.value) },
        ]}
      />
      <Chart
        title={`Net loss each ${step}`}
        note="Defaults less the money that comes back. It can be below zero when old defaults pay back more than new ones cost."
        labels={labels}
        kind="line"
        format={money}
        series={[
          {
            name: "Net loss",
            color: 1,
            values: steps.map((s) => s.net_loss.value),
            low: list((s) => s.net_loss.low),
            high: list((s) => s.net_loss.high),
          },
        ]}
      />
      {steps.some(({ cash: { low } }) => low !== null) && (
        <p className="quiet">
          The <Term of="Range">likely range</Term> aims to hold the real number {Math.round(settings.range * 100)} times out of
          100. It is wider when your past {step}s went up and down a lot, and when you have few loans.
        </p>
      )}

      <h3>
        <Term of="Provision">Provision</Term>, {provision.style === "ifrs9" ? <Term of="IFRS 9">IFRS 9</Term> : <Term of="CECL">CECL</Term>}:{" "}
        {money(provision.total)}
      </h3>
      <p>
        {provision.style === "ifrs9"
          ? "Stage 1 counts the loss from loans that fail in the next 12 months. Stages 2 and 3 count the loss over the whole life of the loan."
          : "Every loan counts the loss over its whole life."}{" "}
        The three scenarios are mixed by their weights.
      </p>
      <Scroll label="Provision by group">
        <table>
          <thead>
            <tr>
              <th scope="col">Group</th>
              <th scope="col" className="number">Loans</th>
              <th scope="col" className="number">Balance</th>
              <th scope="col" className="number">Provision</th>
              <th scope="col" className="number">Share</th>
            </tr>
          </thead>
          <tbody>
            {provision.groups.map((group) => (
              <tr key={group.id}>
                <th scope="row">{GROUPS[group.id] ?? group.id}</th>
                <td className="number">{count(group.loans)}</td>
                <td className="number">{money(group.balance)}</td>
                <td className="number">{money(group.provision)}</td>
                <td className="number">{group.balance > 0 ? percent(group.provision / group.balance, 1) : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Scroll>
      <Scroll label="Provision by scenario">
        <table>
          <thead>
            <tr>
              <th scope="col">Scenario</th>
              <th scope="col" className="number">Weight</th>
              <th scope="col" className="number">Provision if only this one counted</th>
            </tr>
          </thead>
          <tbody>
            {provision.by_scenario.map(({ id, provision: value }) => {
              const one = result.settings.scenarios.find((s) => s.id === id);
              return (
                <tr key={id}>
                  <th scope="row">{one?.label ?? id}</th>
                  <td className="number">{percent(one?.weight ?? 0, 0)}</td>
                  <td className="number">{money(value)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Scroll>

      <h3>Late loans, ranked by money at risk next {step}</h3>
      {result.late_loans.length === 0 ? (
        <p>No open loan is late.</p>
      ) : (
        <>
          <Scroll label="Late loans">
            {/* The roles keep this a table for screen readers on a phone, where the reason gets its own line. */}
            <table className="late" role="table">
              <thead role="rowgroup">
                <tr role="row">
                  <th role="columnheader" scope="col">Loan</th>
                  <th role="columnheader" scope="col" className="number">Days late</th>
                  <th role="columnheader" scope="col" className="number">Balance</th>
                  <th role="columnheader" scope="col" className="number">At risk</th>
                  <th role="columnheader" scope="col">Why</th>
                </tr>
              </thead>
              <tbody role="rowgroup">
                {result.late_loans.slice(0, SHOWN).map((loan) => (
                  <tr role="row" key={loan.loan_id}>
                    <th role="rowheader" scope="row">{loan.loan_id}</th>
                    <td role="cell" className="number">{count(loan.days_late)}</td>
                    <td role="cell" className="number">{money(loan.balance)}</td>
                    <td role="cell" className="number">{money(loan.at_risk)}</td>
                    <td role="cell" className="why">{loan.reasons.join(" ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroll>
          {result.late_loans.length > SHOWN && (
            <p className="quiet">
              These are the first {SHOWN} of {count(result.late_loans.length)}.
              <span className="screen-only"> The full list is in the files below.</span>
            </p>
          )}
        </>
      )}
    </section>
  );
}

/** Move a slider and the forecast follows a moment later. */
function Sliders({ scenario, effect, onChange }: { scenario: Change & { label: string }; effect: number; onChange: (change: Change) => void }) {
  const [draft, setDraft] = useState<Change>(scenario);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(
    () => () => {
      clearTimeout(timer.current);
    },
    [],
  );
  return (
    <fieldset className="sliders">
      <legend>What if? Change the {scenario.label} scenario</legend>
      {SLIDERS.map(({ id, label, min, max, step, show }) => (
        <label key={id}>
          <span>
            {label} <strong>{show(draft[id])}</strong>
          </span>
          <input
            type="range"
            min={min}
            max={max}
            step={step}
            value={draft[id]}
            aria-valuetext={show(draft[id])}
            onChange={(event) => {
              const next = { ...draft, [id]: Number(event.target.value) };
              setDraft(next);
              clearTimeout(timer.current);
              timer.current = setTimeout(() => {
                onChange({
                  unemployment_change: next.unemployment_change,
                  recovery_change: next.recovery_change,
                  early_payoff_change: next.early_payoff_change,
                });
              }, 250);
            }}
          />
        </label>
      ))}
      <p className="quiet">
        We raise defaults by {Math.round(effect * 100)}% for each extra point of unemployment. This comes from US consumer
        loans of all kinds, not from yours. You can change it in the settings.
      </p>
    </fieldset>
  );
}
