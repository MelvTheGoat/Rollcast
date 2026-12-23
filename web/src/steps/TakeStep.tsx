import type { Download } from "../tool.ts";

const FILES: { kind: Download; label: string; file: string }[] = [
  { kind: "workbook", label: "Excel workbook with every step", file: "rollcast-forecast.xlsx" },
  { kind: "forecast", label: "Forecast, CSV", file: "rollcast-forecast.csv" },
  { kind: "loans", label: "Loss for each loan, CSV", file: "rollcast-loans.csv" },
  { kind: "late", label: "Late loans, CSV", file: "rollcast-late-loans.csv" },
  { kind: "settings", label: "Settings used", file: "rollcast-settings.json" },
];

export function TakeStep({ busy, onDownload }: { busy: boolean; onDownload: (kind: Download, file: string) => void }) {
  return (
    <section aria-labelledby="take-title" className="screen-only">
      <h2 id="take-title">7. Take it with you</h2>
      <p>The workbook has formulas from each loan to the total, so an auditor can follow every number.</p>
      <div className="row">
        {FILES.map(({ kind, label, file }) => (
          <button
            key={kind}
            type="button"
            className={kind === "workbook" ? "main" : undefined}
            disabled={busy}
            onClick={() => {
              onDownload(kind, file);
            }}
          >
            {label}
          </button>
        ))}
        <button
          type="button"
          onClick={() => {
            print();
          }}
        >
          Print a report
        </button>
      </div>
      <p className="quiet">These files are made on your computer. They hold your loan data, so treat them with care.</p>
      <p>
        <button
          type="button"
          onClick={() => {
            location.reload();
          }}
        >
          Remove my file from this page
        </button>
      </p>
    </section>
  );
}
