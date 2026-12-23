import type { ChangeMeasure, Explained } from "../engine/change.ts";
import { percent } from "../engine/values.ts";
import type { Money } from "../format.ts";

const NAMES: Record<ChangeMeasure, string> = {
  cash: "Cash",
  net_loss: "Net losses",
  provision: "Provision",
};
const SHOWN = 3;

interface Props {
  explained: Explained | null;
  busy: boolean;
  money: Money;
  onExplain: () => void;
}

/** Why the forecast is not the same as one step earlier. */
export function ChangePart({ explained, busy, money, onExplain }: Props) {
  if (!explained) {
    return (
      <p className="screen-only">
        <button type="button" disabled={busy} onClick={onExplain}>
          Explain what changed since the last snapshot
        </button>
      </p>
    );
  }
  const signed = (value: number): string => `${value < 0 ? "-" : "+"}${money(Math.abs(value))}`;
  return (
    <div>
      <h3>What changed since {explained.from}</h3>
      <p>
        We made the forecast again with only what was known on {explained.from}, and compared the next {explained.steps}{" "}
        {explained.time_step}s from each date. These are the three largest reasons for each change.
      </p>
      {explained.changes.map(({ measure, before, now, causes }) => (
        <div key={measure}>
          <h4>
            {NAMES[measure]}: {money(now)}, before {money(before)} ({signed(now - before)}
            {before !== 0 && `, ${percent(Math.abs(now / before - 1), 1)}`})
          </h4>
          <ul>
            {causes.slice(0, SHOWN).map((cause) => (
              <li key={cause.id}>
                <strong>{signed(cause.amount)}</strong> {cause.text}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}
