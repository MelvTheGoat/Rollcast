import { count, moneyFormat, stepDate } from "../format.ts";
import { NAMES, TARGETS, type Miss, type Misses } from "./data.ts";
import { Hero } from "./Hero.tsx";

const usd = moneyFormat("USD");

export function MissesPage({ misses }: { misses: Misses }) {
  return (
    <>
      <Hero title="The biggest misses">
        <p>
          These are the forecasts that were most wrong over six months. Each pool is listed once for each number. Below each
          miss you see what changed in the lender&apos;s own files, compared with the half year before. The files show what
          changed, not why.
        </p>
      </Hero>
      <div className="sheet">
        <section aria-labelledby="saved">
          <h2 id="saved">Saved forecasts</h2>
          {misses.saved.length === 0 ? (
            <p className="note">No saved forecast has a result for six months yet.</p>
          ) : (
            <ByTarget misses={misses.saved} />
          )}
        </section>
        <section aria-labelledby="test">
          <h2 id="test">Test on past months</h2>
          <ByTarget misses={misses.test} />
        </section>
      </div>
    </>
  );
}

function ByTarget({ misses }: { misses: Miss[] }) {
  return TARGETS.map((target) => (
    <details key={target} open={target === "net_losses"}>
      <summary>
        <strong>{NAMES[target]}</strong>
      </summary>
      <ol className="misses">
        {misses
          .filter((miss) => miss.target === target)
          .map((miss) => (
            <OneMiss key={miss.cik} miss={miss} />
          ))}
      </ol>
    </details>
  ));
}

function OneMiss({ miss }: { miss: Miss }) {
  const show = miss.target === "defaults" ? count : usd;
  const error = miss.actual - miss.forecast;
  const isInside = miss.low !== null && miss.high !== null && miss.actual >= miss.low && miss.actual <= miss.high;
  return (
    <li>
      <a href={`./track-record.html?pool=${miss.cik}`}>{miss.name}</a>, {miss.horizon_in_months} months from{" "}
      {stepDate(`${miss.first_month}-01`, "month")}
      <p>
        Forecast {show(miss.forecast)}
        {miss.low !== null && miss.high !== null && ` (likely ${show(miss.low)} to ${show(miss.high)})`}. What happened:{" "}
        {show(miss.actual)}. That is {show(Math.abs(error))} {error > 0 ? "more" : "less"} than forecast,{" "}
        {isInside ? "still inside" : "outside"} the range.
      </p>
      {miss.what_changed.length > 0 ? (
        <ul>
          {miss.what_changed.map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
      ) : (
        <p>No single number in the files changed enough to explain it.</p>
      )}
    </li>
  );
}
