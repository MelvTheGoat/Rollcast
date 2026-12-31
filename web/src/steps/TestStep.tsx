import type { BacktestRow, Result } from "../engine/forecast.ts";
import { percent } from "../engine/values.ts";
import { plural, stepDate, type Money } from "../format.ts";
import { Term } from "../Term.tsx";
import { Scroll } from "../Scroll.tsx";

const NAMES = { cash: "Cash", defaults: "Defaults", net_loss: "Net loss" } as const;
const total = (rows: BacktestRow[], pick: (row: BacktestRow) => number): number =>
  rows.reduce((sum, row) => sum + pick(row), 0);
const missed = (rows: BacktestRow[], pick: (row: BacktestRow) => number): number =>
  total(rows, (row) => Math.abs(pick(row) - row.actual));

/** The forecast of months that were hidden from the engine, next to what really happened. */
export function TestStep({ result, money }: { result: Result; money: Money }) {
  const { backtest, book } = result;
  const step = book.time_step;
  if (!backtest) {
    return (
      <section aria-labelledby="test-title">
        <h2 id="test-title">5. The test on your past</h2>
        <p>
          There is no test, because the file has {plural(book.snapshots, step)} of history and the test needs six. So we
          cannot say how good this forecast is on your loans.
        </p>
      </section>
    );
  }
  const measures = Object.keys(NAMES) as (keyof typeof NAMES)[];
  return (
    <section aria-labelledby="test-title">
      <h2 id="test-title">5. The test on your past</h2>
      <p>
        We hid the last {plural(backtest.hidden_steps, step)}, made a forecast from the rest and compared it with what
        really happened. This is a <Term of="Backtest" />. The simple method takes the average of the three {step}s
        before.
      </p>
      <ul className="notes">
        {measures.map((measure) => {
          const rows = backtest.rows.filter((row) => row.measure === measure);
          const actual = total(rows, (row) => row.actual);
          const mine = missed(rows, (row) => row.forecast);
          const simple = missed(rows, (row) => row.simple_method);
          return (
            <li key={measure}>
              <strong>{NAMES[measure]}</strong>: we were off by {money(mine)}
              {actual > 0 && ` on ${money(actual)}, or ${percent(mine / actual, 1)}`}. The simple method was off by{" "}
              {money(simple)}. {mine < simple ? "Rollcast was closer." : mine > simple ? "The simple method was closer." : "It is a draw."}
            </li>
          );
        })}
      </ul>
      <Scroll label="Test on your past">
        <table className="past">
          <thead>
            <tr>
              <th scope="col">{step === "month" ? "Month" : "Week"}</th>
              <th scope="col">What</th>
              <th scope="col" className="number">Forecast</th>
              <th scope="col" className="number">Actual</th>
              <th scope="col" className="number">Error</th>
              <th scope="col" className="number">Error of the simple method</th>
            </tr>
          </thead>
          <tbody>
            {measures.flatMap((measure) =>
              backtest.rows
                .filter((row) => row.measure === measure)
                .map((row) => (
                  <tr key={`${measure} ${row.date}`}>
                    <th scope="row">{stepDate(row.date, step)}</th>
                    <td>{NAMES[measure]}</td>
                    <td className="number">{money(row.forecast)}</td>
                    <td className="number">{money(row.actual)}</td>
                    <td className="number">{money(row.forecast - row.actual)}</td>
                    <td className="number">{money(row.simple_method - row.actual)}</td>
                  </tr>
                )),
            )}
          </tbody>
        </table>
      </Scroll>
    </section>
  );
}
