import type { Problem } from "../engine/loans.ts";
import { checkById, columnById } from "../engine/spec.ts";
import { count, fullDate, plural, type Money } from "../format.ts";
import type { Checked } from "../tool.ts";

const LEVELS = {
  stop: { sign: "✕", name: "Must be fixed" },
  left_out: { sign: "−", name: "Rows left out" },
  changed: { sign: "✎", name: "Changed" },
  note: { sign: "i", name: "Please look" },
};

function Item({ problem, money }: { problem: Problem; money: Money }) {
  const check = checkById.get(problem.check);
  const level = LEVELS[problem.level as keyof typeof LEVELS];
  const shown = problem.rows.slice(0, 12);
  const more = problem.count - shown.length;
  const column = columnById.get(problem.column ?? "")?.label;
  return (
    <li className={`problem ${problem.level}`}>
      <span className="level">
        <span aria-hidden="true">{level.sign}</span> {level.name}
      </span>
      <div>
        <strong>{check?.title}</strong>
        {column ? ` (${column})` : ""}
        {problem.detail ? `: ${problem.detail}` : ""}
        <br />
        {check?.action} {check?.meaning}
        {shown.length > 0 && (
          <small>
            {plural(problem.count, "row")}
            {problem.balance > 0 && `, ${money(problem.balance)} owed`}. Row {shown.join(", ")}
            {more > 0 && ` and ${count(more)} more`}.
          </small>
        )}
      </div>
    </li>
  );
}

export function CheckStep({ checked, money }: { checked: Checked; money: Money }) {
  const { problems, canGoOn, snapshots, reportDate, settings } = checked;
  const step = settings.time_step;
  return (
    <section aria-labelledby="check-title">
      <h2 id="check-title">3. What we found in your file</h2>
      {canGoOn && reportDate && (
        <p>
          The file has {plural(snapshots, step)} of history. The latest is {fullDate(reportDate)}, so the forecast starts
          there.
        </p>
      )}
      {problems.length === 0 ? (
        <p>No problems were found.</p>
      ) : (
        <ul className="problems">
          {problems.map((problem) => (
            <Item
              key={`${problem.check} ${problem.column ?? ""} ${problem.detail ?? ""}`}
              problem={problem}
              money={money}
            />
          ))}
        </ul>
      )}
      {!canGoOn && <p className="note">Fix the first problem in the list, or change a match above. Then check the file again.</p>}
    </section>
  );
}
