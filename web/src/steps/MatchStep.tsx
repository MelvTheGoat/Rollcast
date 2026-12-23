import { useRef, useState } from "react";
import { loadMapping, saveMapping, type Mapping, type Options } from "../engine/mapping.ts";
import { columns, type Column } from "../engine/spec.ts";
import { count, plural } from "../format.ts";
import { saveBlob } from "../save.ts";
import type { Opened } from "../tool.ts";

const CHOICES: { id: keyof Options; label: string; options: [string, string][] }[] = [
  { id: "date_order", label: "Dates such as 03/04/2026", options: [["day_first", "Day first: 3 April"], ["month_first", "Month first: March 4"]] },
  { id: "decimal_mark", label: "Decimals", options: [[".", "1,234.56"], [",", "1.234,56"]] },
  { id: "rate_unit", label: "Interest rate", options: [["percent", "12.5 means 12.5%"], ["fraction", "0.125 means 12.5%"]] },
  { id: "rate_period", label: "The rate is for a", options: [["year", "Year"], ["month", "Month"], ["week", "Week"]] },
  { id: "days_late_unit", label: "Days late counts", options: [["days", "Days"], ["payments", "Missed payments"]] },
  {
    id: "payment_every",
    label: "A payment is due every",
    options: [["week", "Week"], ["two_weeks", "Two weeks"], ["month", "Month"], ["quarter", "Quarter"]],
  },
  { id: "empty_days_late", label: "Empty days late means", options: [["on_time", "On time"], ["leave_out", "Not known, leave the row out"]] },
];
const ENDS = ["end_date", "months_left", "weeks_left"];

interface Props {
  opened: Opened;
  mapping: Mapping;
  reportDate: string;
  busy: boolean;
  onMapping: (mapping: Mapping) => void;
  onReportDate: (date: string) => void;
  onGo: () => void;
}

export function MatchStep({ opened, mapping, reportDate, busy, onMapping, onReportDate, onGo }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [message, setMessage] = useState("");
  const matched = mapping.columns;

  const missing = columns.filter(({ id, need }) => need === "needed" && !matched[id]).map(({ label }) => label);
  if (!ENDS.some((id) => matched[id])) missing.push("End date, months left or weeks left");
  const needsDate = !matched.snapshot_date && !reportDate;

  const choose = (id: string, header: string): void => {
    const others = Object.entries(matched).filter(([name, used]) => name !== id && used !== header);
    onMapping({ ...mapping, columns: Object.fromEntries(header ? [...others, [id, header]] : others) });
  };
  const load = async (file: File): Promise<void> => {
    try {
      const saved = loadMapping(await file.text());
      const gone = Object.values(saved.columns).filter((header) => !opened.headers.includes(header));
      onMapping({ ...saved, columns: Object.fromEntries(Object.entries(saved.columns).filter(([, h]) => !gone.includes(h))) });
      setMessage(gone.length ? `These columns are not in this file: ${gone.join(", ")}.` : "The saved matches are used.");
    } catch (error) {
      setMessage((error as Error).message);
    }
  };

  const row = (column: Column) => {
    const header = matched[column.id];
    const examples = header === undefined ? [] : (opened.examples[opened.headers.indexOf(header)] ?? []);
    return (
      <tr key={column.id}>
        <th scope="row">
          <label htmlFor={`match-${column.id}`}>{column.label}</label>
          <small id={`about-${column.id}`}>{column.meaning}</small>
        </th>
        <td>
          <select
            id={`match-${column.id}`}
            aria-describedby={`about-${column.id}`}
            value={header ?? ""}
            onChange={(event) => {
              choose(column.id, event.target.value);
            }}
          >
            <option value="">Not in the file</option>
            {opened.headers.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
          <small>{examples.length ? `For example ${examples.join(" · ")}` : ""}</small>
        </td>
      </tr>
    );
  };
  const table = (wanted: Column[]) => (
    <table className="match">
      <thead>
        <tr>
          <th scope="col">What we need</th>
          <th scope="col">Column in your file</th>
        </tr>
      </thead>
      <tbody>{wanted.map(row)}</tbody>
    </table>
  );
  const useful = columns.filter(({ need }) => need === "useful");
  const found = useful.filter(({ id }) => matched[id]).length;

  return (
    <section aria-labelledby="match-title">
      <h2 id="match-title">2. Match the columns</h2>
      <p>
        {opened.name} has {plural(opened.count, "row")} and {plural(opened.headers.length, "column")}. We guessed the
        matches. Please check them.
      </p>
      {table(columns.filter(({ need }) => need !== "useful"))}
      {!matched.snapshot_date && (
        <p>
          <label htmlFor="report-date">Your file has no snapshot date. What day is it from?</label>{" "}
          <input
            id="report-date"
            type="date"
            value={reportDate}
            onChange={(event) => {
              onReportDate(event.target.value);
            }}
          />
        </p>
      )}
      <details>
        <summary>
          Useful columns: {count(found)} of {count(useful.length)} found
        </summary>
        {table(useful)}
      </details>
      <details open={opened.dateOrderUnclear}>
        <summary>How to read the values</summary>
        {opened.dateOrderUnclear && <p className="note">Your dates could be read both ways. Please check the first choice.</p>}
        <div className="fields">
          {CHOICES.map(({ id, label, options }) => (
            <label key={id}>
              {label}
              <select
                value={mapping.options[id]}
                onChange={(event) => {
                  onMapping({ ...mapping, options: { ...mapping.options, [id]: event.target.value } });
                }}
              >
                {options.map(([value, text]) => (
                  <option key={value} value={value}>
                    {text}
                  </option>
                ))}
              </select>
            </label>
          ))}
        </div>
      </details>
      {missing.length > 0 && <p className="note">Still needed: {missing.join(", ")}.</p>}
      <div className="row">
        <button type="button" className="main" disabled={busy || missing.length > 0 || needsDate} onClick={onGo}>
          These are right, check my file
        </button>
        <button
          type="button"
          onClick={() => {
            saveBlob(new Blob([saveMapping(mapping)], { type: "application/json" }), "rollcast-columns.json");
          }}
        >
          Save the matches for next month
        </button>
        <button type="button" onClick={() => input.current?.click()}>
          Use saved matches
        </button>
        <input
          ref={input}
          type="file"
          hidden
          accept=".json"
          aria-label="Saved matches"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) void load(file);
            event.target.value = "";
          }}
        />
      </div>
      <p role="status">{message}</p>
    </section>
  );
}
