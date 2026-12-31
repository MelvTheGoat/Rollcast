import { fullDate } from "../format.ts";
import { CODE } from "../links.ts";
import type { Status } from "./data.ts";
import { Hero } from "./Hero.tsx";

export function StatusPage({ status }: { status: Status }) {
  const wrong = status.checks.filter((check) => check.ok === false).length;
  return (
    <>
      <Hero title="Status">
        <p>
          A job looks for problems each time new files are loaded. The last look was on {fullDate(status.checked_on)}.{" "}
          {wrong === 0 ? "It found no problem." : `It found ${wrong === 1 ? "one problem" : `${wrong} problems`}.`}
        </p>
      </Hero>
      <div className="sheet">
        <section aria-labelledby="checks-title">
          <h2 id="checks-title">What the job looks at</h2>
          <ul className="problems checks">
            {status.checks.map((check) => (
              <li key={check.name} className={check.ok === false ? "problem stop" : "problem"}>
                <span className="level">{check.ok === null ? "Not known yet" : check.ok ? "All well" : "Problem"}</span>
                <span>
                  <strong>{check.name}</strong>
                  <br />
                  {check.text}
                </span>
              </li>
            ))}
          </ul>
          {status.model_in_use && (
            <p>
              Model in use: <a href={`${CODE}/releases/tag/${status.model_in_use}`}>{status.model_in_use}</a>, with the checks
              it passed.
            </p>
          )}
        </section>
      </div>
    </>
  );
}
