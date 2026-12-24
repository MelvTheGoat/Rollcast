import { columns } from "../engine/spec.ts";

const needed = columns.filter(({ need }) => need === "needed");

/** What a visitor wants to know before they choose a file. */
export function Before() {
  return (
    <>
      <section aria-labelledby="needs-title">
        <h2 id="needs-title">What your file needs</h2>
        <p>
          One row for each loan and each month, with these columns. Your names for them can be different: the tool guesses
          which is which, and you can change it.
        </p>
        <dl className="facts">
          {needed.map(({ id, label, meaning }) => (
            <div key={id}>
              <dt>{label}</dt>
              <dd>{meaning}</dd>
            </div>
          ))}
          <div>
            <dt>End of the loan</dt>
            <dd>The end date, or the months or weeks that are left.</dd>
          </div>
        </dl>
        <p>
          With three months of history the tool learns from your own loans. With six it also tests itself on your past.
          Leave out names, addresses and phone numbers. They are not needed.
        </p>
      </section>
      <section aria-labelledby="gives-title">
        <h2 id="gives-title">What you get back</h2>
        <ul>
          <li>Cash, defaults and net losses for each of the next 12 months, with a likely range.</li>
          <li>The provision under IFRS 9 or CECL.</li>
          <li>The late loans in order of money at risk, each with the reason.</li>
          <li>A test on your own past months, which shows how far off the forecast would have been.</li>
          <li>An Excel workbook with formulas, so an auditor can follow every number.</li>
        </ul>
        <p>
          We also save forecasts for public US car loan pools before the results are known.{" "}
          <a href="./track-record.html">See how they did, also when they were wrong</a>.
        </p>
      </section>
    </>
  );
}
