import { useState } from "react";
import { settingsProblems, statusLabels, type Settings } from "../engine/settings.ts";
import { engine, statuses } from "../engine/spec.ts";
import { Term } from "../Term.tsx";
import { Scroll } from "../Scroll.tsx";

const OPEN = 5;
/** The user types percents. The chance to stay is what is left over. */
type Typed = string[][];

const toTyped = (moves: number[][]): Typed =>
  moves.map((row) => row.map((share) => (share ? String(Math.round(share * 1e4) / 100) : "")));

function toMoves(typed: Typed): number[][] {
  return typed.map((row, i) => {
    const shares = row.map((text, j) => (i === j ? 0 : Number(text || 0) / 100));
    const stay = 1 - shares.reduce((a, b) => a + b, 0);
    return shares.map((share, j) => (i === j ? stay : share));
  });
}

interface Props {
  settings: Settings;
  needsMoves: boolean;
  busy: boolean;
  onUse: (settings: Settings) => void;
}

export function SettingsForm({ settings, needsMoves, busy, onUse }: Props) {
  const [draft, setDraft] = useState(settings);
  const [typed, setTyped] = useState<Typed | null>(
    settings.typed_moves ? toTyped(settings.typed_moves) : needsMoves ? toTyped(engine.starter_moves.map(() => new Array<number>(7).fill(0))) : null,
  );
  const labels = statusLabels(draft);
  const { provision, recovery } = draft;
  const step = draft.time_step;

  const next: Settings = { ...draft, scenarios: settings.scenarios, typed_moves: typed && toMoves(typed) };
  const canUseModel = step === "month" && !typed;
  const isEmpty = typed?.every((row, i) => row.every((text, j) => i === j || !Number(text || 0))) ?? false;
  const problems = settingsProblems(next);
  if (typed && toMoves(typed).some((row) => row.some((share) => !(share >= 0)))) {
    problems.splice(0, problems.length, "Each row of the table of moves can hold 100% at most.");
  }

  const number = (
    label: React.ReactNode,
    value: number | null,
    set: (value: number | null) => void,
    options: { min: number; max: number; scale?: number; hint?: string },
  ) => {
    const scale = options.scale ?? 1;
    return (
      <label>
        <span>{label}</span>
        <input
          type="number"
          min={options.min}
          max={options.max}
          step="any"
          value={value === null ? "" : Math.round(value * scale * 1e6) / 1e6}
          placeholder={options.hint}
          onChange={(event) => {
            set(event.target.value === "" ? null : Number(event.target.value) / scale);
          }}
        />
      </label>
    );
  };

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (!problems.length) onUse(next);
      }}
    >
      {typed ? (
        <fieldset>
          <legend>Your own table of moves, in percent for one {step}</legend>
          <p>
            Out of 100 loans in each row, how many move to each group in the next {step}? Leave a cell empty for 0. The
            grey cell is what is left over.
          </p>
          <Scroll label="Your own table of moves">
            <table className="moves">
              <thead>
                <tr>
                  <th scope="col">From, then to</th>
                  {statuses.map(({ id }) => (
                    <th scope="col" key={id}>
                      {labels[id]}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {typed.slice(0, OPEN).map((row, i) => (
                  <tr key={statuses[i]?.id}>
                    <th scope="row">{labels[statuses[i]?.id ?? ""]}</th>
                    {row.map((text, j) => (
                      <td key={statuses[j]?.id}>
                        {i === j ? (
                          <output>{((toMoves(typed)[i]?.[j] ?? 0) * 100).toFixed(1)}</output>
                        ) : (
                          <input
                            type="number"
                            min={0}
                            max={100}
                            step="any"
                            aria-label={`From ${labels[statuses[i]?.id ?? ""] ?? ""} to ${labels[statuses[j]?.id ?? ""] ?? ""}`}
                            value={text}
                            onChange={(event) => {
                              const value = event.target.value;
                              setTyped(typed.map((cells, r) => cells.map((cell, c) => (r === i && c === j ? value : cell))));
                            }}
                          />
                        )}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </Scroll>
          <div className="row">
            <button type="button" onClick={() => { setTyped(toTyped(engine.starter_moves)); }}>
              Fill in example numbers
            </button>
            {!needsMoves && (
              <button type="button" onClick={() => { setTyped(null); }}>
                Learn the moves from my file instead
              </button>
            )}
          </div>
          <p className="quiet">The example numbers are made up. They only show the form. Do not use the result for a real book.</p>
        </fieldset>
      ) : (
        <button
          type="button"
          onClick={() => {
            setTyped(toTyped(engine.starter_moves.map(() => new Array<number>(7).fill(0))));
          }}
        >
          Type in my own table of moves
        </button>
      )}

      <div className="fields">
        {number(`${step === "month" ? "Months" : "Weeks"} to forecast`, draft.steps, (value) => { setDraft({ ...draft, steps: value ?? 0 }); }, { min: 1, max: 60 })}
        {number(
          <><Term of="Recovery">Recovery</Term> after default, %</>,
          recovery.share,
          (share) => { setDraft({ ...draft, recovery: { ...recovery, share } }); },
          { min: 0, max: 100, scale: 100, hint: "learn from my file" },
        )}
        {number(`${step === "month" ? "Months" : "Weeks"} until it is all back`, recovery.steps, (steps) => { setDraft({ ...draft, recovery: { ...recovery, steps } }); }, { min: 1, max: 120, hint: "learn from my file" })}
        {canUseModel && (
          <label>
            <span><Term of="Built-in model">Built-in model</Term></span>
            <select
              value={draft.built_in_model}
              onChange={(event) => {
                setDraft({ ...draft, built_in_model: event.target.value as Settings["built_in_model"] });
              }}
            >
              <option value="auto">Pick by loan type</option>
              <option value="car_loans">Car loans</option>
              <option value="small_business">Small business loans</option>
              <option value="none">None, only my own loans</option>
            </select>
          </label>
        )}
        <label>
          <span><Term of="Provision">Provision</Term> style</span>
          <select
            value={provision.style}
            onChange={(event) => {
              setDraft({ ...draft, provision: { ...provision, style: event.target.value as "ifrs9" | "cecl" } });
            }}
          >
            <option value="ifrs9">IFRS 9, three stages</option>
            <option value="cecl">CECL, lifetime loss</option>
          </select>
        </label>
        {number("Stage 2 starts at, days late", provision.stage_2_days, (value) => { setDraft({ ...draft, provision: { ...provision, stage_2_days: value ?? 0 } }); }, { min: 1, max: 30 })}
        {number("Stage 3 starts at, days late", provision.stage_3_days, (value) => { setDraft({ ...draft, provision: { ...provision, stage_3_days: value ?? 0 } }); }, { min: 2, max: 90 })}
        <label>
          <span>Later losses</span>
          <select
            value={provision.discount}
            onChange={(event) => {
              setDraft({ ...draft, provision: { ...provision, discount: event.target.value as "loan_rate" | "none" } });
            }}
          >
            <option value="loan_rate">Turn into today&apos;s money</option>
            <option value="none">Leave as they are</option>
          </select>
        </label>
        {number("Rise in defaults for each point of unemployment, %", draft.unemployment_effect, (value) => { setDraft({ ...draft, unemployment_effect: value ?? 0 }); }, { min: 0, max: 100, scale: 100 })}
        {number("A loan is in default at, days late", draft.default_days, (value) => { setDraft({ ...draft, default_days: value ?? 0 }); }, { min: 2, max: 1080 })}
        {draft.late_bands.map((days, i) => (
          <label key={i}>
            <span>Late band {i + 1} starts at, days</span>
            <input
              type="number"
              min={1}
              max={720}
              value={days}
              onChange={(event) => {
                setDraft({ ...draft, late_bands: draft.late_bands.map((old, k) => (k === i ? Number(event.target.value) : old)) });
              }}
            />
          </label>
        ))}
      </div>
      {problems.length > 0 && <p className="note">{problems.join(". ")}</p>}
      <button type="submit" className="main" disabled={busy || problems.length > 0 || isEmpty}>
        {needsMoves ? "Forecast with these numbers" : "Use these settings"}
      </button>
    </form>
  );
}
