// Small charts drawn as SVG. Each one can be read with a pointer, with the keyboard and as a table.

import { useId, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { Scroll } from "./Scroll.tsx";

export interface Series {
  name: string;
  /** Place in the fixed order of colours. The same thing always has the same colour. */
  color: 1 | 2 | 3;
  values: number[];
  /** Low and high ends of the likely range. */
  low?: (number | null)[];
  high?: (number | null)[];
}

interface Props {
  title: string;
  note?: ReactNode;
  labels: string[];
  series: Series[];
  kind: "line" | "column";
  format: (value: number, short?: boolean) => string;
}

const HEIGHT = 240;
const PLOT = { top: 12, right: 12, bottom: 28, left: 60 };

/** Clean steps for the axis, such as 0, 20, 40. */
export function axisTicks(low: number, high: number, wanted = 4): number[] {
  const span = high - low || Math.abs(high) || 1;
  const rough = span / wanted;
  const size = 10 ** Math.floor(Math.log10(rough));
  const step = size * ([1, 2, 2.5, 5, 10].find((times) => times * size >= rough) ?? 10);
  const first = Math.floor(low / step);
  const last = Math.max(first + 1, Math.ceil(high / step));
  return Array.from({ length: last - first + 1 }, (_, i) => (first + i) * step);
}

/** The width of an element, kept up to date. */
function useWidth(): [React.RefObject<HTMLDivElement | null>, number] {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(640);
  useLayoutEffect(() => {
    if (!box.current) return;
    const watcher = new ResizeObserver(([entry]) => {
      if (entry) setWidth(Math.max(260, Math.round(entry.contentRect.width)));
    });
    watcher.observe(box.current);
    return () => {
      watcher.disconnect();
    };
  }, []);
  return [box, width];
}

export function Chart({ title, note, labels, series, kind, format }: Props) {
  const [box, width] = useWidth();
  const [active, setActive] = useState<number | null>(null);
  const titleId = useId();
  const all = series.flatMap(({ values, low, high }) => [...values, ...(low ?? []), ...(high ?? [])]);
  const known = all.filter((value) => value !== null);
  const ticks = axisTicks(Math.min(0, ...known), Math.max(0, ...known));
  const [bottom, top] = [ticks[0] ?? 0, ticks.at(-1) ?? 1];
  const [plotWidth, plotHeight] = [width - PLOT.left - PLOT.right, HEIGHT - PLOT.top - PLOT.bottom];
  const slot = plotWidth / labels.length;
  const x = (i: number): number => PLOT.left + slot * (i + 0.5);
  const y = (value: number): number => PLOT.top + ((top - value) / (top - bottom)) * plotHeight;
  const every = Math.ceil(labels.length / Math.max(2, Math.floor(plotWidth / 72)));
  const hasRange = series.some(({ low }) => low?.some((value) => value !== null));

  const move = (event: PointerEvent<SVGSVGElement>): void => {
    const place = event.clientX - event.currentTarget.getBoundingClientRect().left - PLOT.left;
    setActive(Math.min(labels.length - 1, Math.max(0, Math.floor(place / slot))));
  };
  const press = (event: KeyboardEvent): void => {
    const change = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (change === undefined) return;
    event.preventDefault();
    setActive((now) => Math.min(labels.length - 1, Math.max(0, now === null ? 0 : now + change)));
  };

  return (
    <figure className="chart" aria-labelledby={titleId}>
      <figcaption>
        <strong id={titleId}>{title}</strong>
        {note && <span className="quiet">{note}</span>}
        {(series.length > 1 || hasRange) && (
          <span className="legend">
            {series.map(({ name, color }) => (
              <span key={name}>
                <i className={`key ${kind} fill-${color}`} /> {name}
              </span>
            ))}
            {hasRange && (
              <span>
                <i className="key band fill-1" /> likely range
              </span>
            )}
          </span>
        )}
      </figcaption>
      <div className="plot" ref={box}>
        <svg
          width={width}
          height={HEIGHT}
          role="img"
          tabIndex={0}
          aria-label={`${title}. Use the left and right arrow keys to read the values, or open the table below.`}
          onPointerMove={move}
          onPointerLeave={() => {
            setActive(null);
          }}
          onBlur={() => {
            setActive(null);
          }}
          onKeyDown={press}
        >
          {ticks.map((tick) => (
            <g key={tick}>
              <line className={tick === 0 ? "axis" : "grid"} x1={PLOT.left} x2={width - PLOT.right} y1={y(tick)} y2={y(tick)} />
              <text x={PLOT.left - 8} y={y(tick)} dy="0.32em" textAnchor="end">
                {format(tick, true)}
              </text>
            </g>
          ))}
          {labels.map((label, i) =>
            i % every === 0 ? (
              <text key={label} x={x(i)} y={HEIGHT - 8} textAnchor="middle">
                {label}
              </text>
            ) : null,
          )}
          {active !== null && kind === "line" && (
            <line className="cross" x1={x(active)} x2={x(active)} y1={PLOT.top} y2={HEIGHT - PLOT.bottom} />
          )}
          {active !== null && kind === "column" && (
            <rect className="lift" x={x(active) - slot / 2} width={slot} y={PLOT.top} height={plotHeight} />
          )}
          {kind === "line"
            ? series.map((line) => <Line key={line.name} line={line} x={x} y={y} active={active} />)
            : series.map((bars, s) => {
                const each = Math.min(24, (slot * 0.7) / series.length);
                const start = (i: number): number => x(i) + (s - series.length / 2) * each;
                return bars.values.map((value, i) => (
                  <path
                    key={`${bars.name} ${labels[i] ?? ""}`}
                    className={`fill-${bars.color}`}
                    d={column(start(i) + 1, y(0), each - 2, y(value) - y(0))}
                  />
                ));
              })}
        </svg>
        {active !== null && (
          <div className={active > labels.length / 2 ? "tip left" : "tip"} style={{ left: x(active) }} role="status">
            <span className="quiet">{labels[active]}</span>
            {series.map(({ name, color, values, low, high }) => (
              <span key={name}>
                <i className={`key line fill-${color}`} /> <strong>{format(values[active] ?? 0)}</strong> {name}
                {typeof low?.[active] === "number" && typeof high?.[active] === "number" && (
                  <small>
                    likely {format(low[active])} to {format(high[active])}
                  </small>
                )}
              </span>
            ))}
          </div>
        )}
      </div>
      <details>
        <summary>Show as a table</summary>
        <Scroll label={title}>
          <table>
            <thead>
              <tr>
                <th scope="col">Date</th>
                {series.flatMap(({ name, low }) => [
                  <th scope="col" className="number" key={name}>
                    {name}
                  </th>,
                  ...(hasRange && low
                    ? [
                        <th scope="col" className="number" key={`${name} range`}>
                          Likely range
                        </th>,
                      ]
                    : []),
                ])}
              </tr>
            </thead>
            <tbody>
              {labels.map((label, i) => (
                <tr key={label}>
                  <th scope="row">{label}</th>
                  {series.flatMap(({ name, values, low, high }) => [
                    <td className="number" key={name}>
                      {format(values[i] ?? 0)}
                    </td>,
                    ...(hasRange && low
                      ? [
                          <td className="number" key={`${name} range`}>
                            {format(low[i] ?? 0)} to {format(high?.[i] ?? 0)}
                          </td>,
                        ]
                      : []),
                  ])}
                </tr>
              ))}
            </tbody>
          </table>
        </Scroll>
      </details>
    </figure>
  );
}

function Line({
  line,
  x,
  y,
  active,
}: {
  line: Series;
  x: (i: number) => number;
  y: (value: number) => number;
  active: number | null;
}) {
  const path = (values: number[]): string => values.map((value, i) => `${x(i)},${y(value)}`).join("L");
  const low = line.low?.filter((value) => value !== null) ?? [];
  const high = line.high?.filter((value) => value !== null) ?? [];
  const dot = active ?? line.values.length - 1;
  return (
    <>
      {low.length > 0 && (
        <path
          className={`band fill-${line.color}`}
          d={`M${path(high)}L${low.map((value, i) => `${x(i)},${y(value)}`).reverse().join("L")}Z`}
        />
      )}
      <path className={`stroke-${line.color}`} d={`M${path(line.values)}`} />
      <circle className={`fill-${line.color}`} cx={x(dot)} cy={y(line.values[dot] ?? 0)} r={5} />
    </>
  );
}

/** A column with a flat foot on the zero line and round corners at the other end. */
function column(left: number, foot: number, width: number, height: number): string {
  const round = Math.min(4, Math.abs(height), width / 2);
  const sign = Math.sign(height) || 1;
  const end = foot + height;
  return (
    `M${left},${foot}V${end - sign * round}Q${left},${end} ${left + round},${end}` +
    `H${left + width - round}Q${left + width},${end} ${left + width},${end - sign * round}V${foot}Z`
  );
}
