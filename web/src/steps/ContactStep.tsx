import { useState } from "react";
import type { Comparison } from "../engine/contact.ts";
import { percent } from "../engine/values.ts";
import { count, type Money } from "../format.ts";

const WAITING = [
  { oneIn: 10, label: "1 in 10" },
  { oneIn: 5, label: "1 in 5" },
  { oneIn: 2, label: "1 in 2" },
];

const VERDICTS: Record<Comparison["verdict"], string> = {
  helps: "The contacted loans paid more, and by more than luck alone would explain.",
  hurts: "The contacted loans paid less, and by more than luck alone would explain.",
  not_clear: "The difference is so small that luck alone could explain it. Wait longer, or test with more loans.",
  too_few: "There are fewer than 30 loans in one of the groups. That is too few to say anything.",
};

interface Props {
  late: number;
  comparison: Comparison | null;
  busy: boolean;
  money: Money;
  onSplit: (oneIn: number) => void;
  onMeasure: (file: File) => void;
}

/** Split the late loans into two random groups, and compare the groups later. */
export function ContactStep({ late, comparison, busy, money, onSplit, onMeasure }: Props) {
  const [oneIn, setOneIn] = useState(5);
  return (
    <section aria-labelledby="contact-title" className="screen-only">
      <h2 id="contact-title">8. Test if contact helps</h2>
      <p>
        The list of late loans shows where the money is at risk. It does not show that a call brings money in, because some
        borrowers pay anyway. A simple test can show it: a random part of the list waits, and you compare the two groups later.
      </p>
      <ol>
        <li>
          Save the groups. Contact the loans marked &quot;contact&quot; as usual, and leave out the ones marked
          &quot;wait&quot;. Send every letter that the law or the contract asks for to both.
        </li>
        <li>After a month or more, open your new loan file here and add the groups file below.</li>
      </ol>
      {late > 1 && (
        <div className="row">
          <label>
            <span>Loans that wait:</span>{" "}
            <select
              value={oneIn}
              onChange={(event) => {
                setOneIn(Number(event.target.value));
              }}
            >
              {WAITING.map((option) => (
                <option key={option.oneIn} value={option.oneIn}>
                  {option.label}, {count(Math.round(late / option.oneIn))} loans
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              onSplit(oneIn);
            }}
          >
            Save the two groups
          </button>
        </div>
      )}
      <p>
        <label>
          Groups file from an earlier month:{" "}
          <input
            type="file"
            accept=".csv"
            disabled={busy}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) onMeasure(file);
              event.target.value = "";
            }}
          />
        </label>
      </p>
      {comparison && <Outcome comparison={comparison} money={money} />}
      <p className="quiet">
        The groups are picked by chance from the ranked list. Rollcast never uses a place, age, sex or similar facts for this.
      </p>
    </section>
  );
}

function Outcome({ comparison, money }: { comparison: Comparison; money: Money }) {
  const { paid, defaults, made, until, verdict } = comparison;
  return (
    <div role="status">
      <h3>
        What happened from {made} to {until}
      </h3>
      <p>
        <strong>{VERDICTS[verdict]}</strong>
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Group</th>
            <th scope="col" className="number">Loans</th>
            <th scope="col" className="number">Owed at the start</th>
            <th scope="col" className="number">Paid by each loan</th>
            <th scope="col" className="number">Went into default</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Contact</th>
            <td className="number">{count(comparison.contact_loans)}</td>
            <td className="number">{money(comparison.contact_balance)}</td>
            <td className="number">{money(paid.contact)}</td>
            <td className="number">{percent(defaults.contact, 1)}</td>
          </tr>
          <tr>
            <th scope="row">Wait</th>
            <td className="number">{count(comparison.wait_loans)}</td>
            <td className="number">{money(comparison.wait_balance)}</td>
            <td className="number">{money(paid.wait)}</td>
            <td className="number">{percent(defaults.wait, 1)}</td>
          </tr>
        </tbody>
      </table>
      {verdict !== "too_few" && (
        <p>
          On average, a contacted loan paid {money(Math.abs(paid.difference))} {paid.difference < 0 ? "less" : "more"} than a loan
          that waited. The true difference is likely between {money(paid.low)} and {money(paid.high)}, where a number below zero
          means less. For all contacted loans together, the difference is about {money(comparison.total_gain)}.
        </p>
      )}
    </div>
  );
}
