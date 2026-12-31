import { count, moneyFormat, stepDate } from "../format.ts";
import numbers from "./preview.json";

export interface Preview {
  loans: number;
  late: number;
  dates: string[];
  cash: number[];
  net_loss: number;
}

const { loans, late, dates, cash, net_loss: netLoss }: Preview = numbers;
const money = moneyFormat(null);
const top = Math.max(...cash);
const SLOT = 20;
const TALL = 90;

/** What the tool gives back, with the real result of the first sample. */
export function SamplePreview({ busy, onOpen }: { busy: boolean; onOpen: () => void }) {
  const [first = "", last = ""] = [dates[0], dates.at(-1)];
  return (
    <aside className="preview" aria-labelledby="preview-title">
      <h2 id="preview-title">What you get, with {count(loans)} made-up car loans</h2>
      <p className="figure">{money(cash.reduce((a, b) => a + b, 0), true)}</p>
      <p>cash to expect in the next {dates.length} months</p>
      <div className="bars">
        <svg viewBox={`0 0 ${dates.length * SLOT} ${TALL}`} preserveAspectRatio="none" aria-hidden="true">
          {cash.map((value, i) => (
            <rect key={dates[i]} x={i * SLOT + 2} width={SLOT - 4} y={TALL * (1 - value / top)} height={(TALL * value) / top} />
          ))}
        </svg>
        <p>
          <span>
            <span className="month">{stepDate(first, "month")}: </span>
            {money(cash[0] ?? 0, true)}
          </span>
          <span>
            <span className="month">{stepDate(last, "month")}: </span>
            {money(cash.at(-1) ?? 0, true)}
          </span>
        </p>
      </div>
      <dl>
        <div>
          <dt>Net loss in the same time</dt>
          <dd>{money(netLoss, true)}</dd>
        </div>
        <div>
          <dt>Late loans, ranked by money at risk</dt>
          <dd>{count(late)}</dd>
        </div>
      </dl>
      <button type="button" disabled={busy} onClick={onOpen}>
        Open this sample
      </button>
    </aside>
  );
}
