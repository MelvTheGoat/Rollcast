import type { Result } from "../engine/forecast.ts";
import { percent } from "../engine/values.ts";
import { statusLabels } from "../engine/settings.ts";
import { count, plural } from "../format.ts";
import { Term } from "../Term.tsx";
import { Scroll } from "../Scroll.tsx";

const MODELS: Record<string, string> = {
  car_loans: "US car loans",
  small_business: "US small business loans",
};

/** Which way the moves were found, how much the user's own loans count, and the moves themselves. */
export function LearnStep({ result }: { result: Result }) {
  const { moves, book, settings, warnings } = result;
  const labels = statusLabels(settings);
  const names = moves.statuses.map((id) => labels[id] ?? id);
  const seen = moves.seen.reduce((total, row) => total + row.reduce((a, b) => a + b, 0), 0);
  const step = book.time_step;
  const isAlone = result.case === "no_history" && moves.own_weight === 0;
  const source = settings.typed_moves
    ? "the numbers you typed in"
    : moves.built_in === null
      ? "a made-up starter table that only fills the gaps"
      : `the built-in model, which learned from ${MODELS[moves.built_in] ?? "other loans"}`;
  return (
    <section aria-labelledby="learn-title">
      <h2 id="learn-title">4. What your loans tell us</h2>
      {isAlone ? (
        <p>
          Your file has no history to learn from, so the forecast uses only {source}. It is{" "}
          <strong>not tested on your loans</strong>.
        </p>
      ) : (
        <p>
          We learned from {plural(seen, "move")} over {plural(book.snapshots, step)} in your file. Your own loans have{" "}
          <strong>{percent(moves.own_weight, 1)} of the weight</strong>. The rest comes from {source}.
        </p>
      )}
      {warnings.length > 0 && (
        <ul className="notes">
          {warnings.map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
      )}
      <h3>
        <Term of="Table of moves">Table of moves</Term>: out of 100 loans, how many move in one {step}
      </h3>
      <Scroll label="Table of moves">
        <table className="moves">
          <thead>
            <tr>
              <th scope="col">From, then to</th>
              {names.map((name) => (
                <th scope="col" className="number" key={name}>
                  {name}
                </th>
              ))}
              <th scope="col" className="number">
                Moves seen
              </th>
            </tr>
          </thead>
          <tbody>
            {moves.chance.slice(0, 5).map((row, i) => (
              <tr key={names[i]}>
                <th scope="row">{names[i]}</th>
                {row.map((chance, j) => (
                  // The deeper the lime, the more loans make this move.
                  <td key={names[j]} className="number" style={{ "--share": chance } as React.CSSProperties}>
                    {(chance * 100).toFixed(1)}
                  </td>
                ))}
                <td className="number plain">{count((moves.seen[i] ?? []).reduce((a, b) => a + b, 0))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Scroll>
    </section>
  );
}
