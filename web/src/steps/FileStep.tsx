import { useRef, useState, type DragEvent } from "react";

const SAMPLES = [
  { file: "sample-car-loans.csv", name: "Car loans", about: "18 months, CSV" },
  { file: "sample-business-loans.xlsx", name: "Small business loans", about: "15 months, Excel" },
  { file: "sample-personal-loans.csv", name: "Short personal loans", about: "30 weeks, CSV" },
];

export const FIRST_SAMPLE = "sample-car-loans.csv";

export async function loadSample(name: string): Promise<File> {
  try {
    const answer = await fetch(`samples/${name}`);
    if (answer.ok) return new File([await answer.blob()], name);
  } catch {
    // The same words as for a file that is not there.
  }
  throw new Error("The sample could not be loaded. It needs the internet the first time. Your own files do not.");
}

interface Props {
  busy: boolean;
  /** True once the page can be used without the internet. */
  isOffline: boolean;
  onFile: (file: File) => void;
  onSample: (name: string) => void;
}

export function FileStep({ busy, isOffline, onFile, onSample }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [isOver, setIsOver] = useState(false);

  const drop = (event: DragEvent): void => {
    event.preventDefault();
    setIsOver(false);
    const file = event.dataTransfer.files[0];
    if (file && !busy) onFile(file);
  };

  return (
    <section aria-labelledby="file-title">
      <h2 id="file-title">1. Choose your loan file</h2>
      <div
        className={isOver ? "drop over" : "drop"}
        onDragOver={(event) => {
          event.preventDefault();
          setIsOver(true);
        }}
        onDragLeave={() => {
          setIsOver(false);
        }}
        onDrop={drop}
      >
        <button type="button" className="main" disabled={busy} onClick={() => input.current?.click()}>
          Choose a file
        </button>
        <input
          ref={input}
          type="file"
          hidden
          aria-label="Loan file"
          accept=".csv,.txt,.tsv,.xlsx,.parquet"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) onFile(file);
            event.target.value = "";
          }}
        />
        <p>
          or drop it here. CSV, Excel or Parquet, with one row for each loan, or for each loan and month.
        </p>
      </div>
      <p>No file at hand? Try a sample. The loans are made up.</p>
      <div className="row">
        {SAMPLES.map(({ file, name, about }) => (
          <button key={file} type="button" disabled={busy} onClick={() => { onSample(file); }}>
            Sample: {name} <span className="quiet">{about}</span>
          </button>
        ))}
      </div>
      <p className="privacy">
        <strong>Your file stays on this computer.</strong> All the work happens in this page. {isOffline
          ? "Do not take our word for it: switch off your internet now and use the tool."
          : "The browser stops this page from sending anything to other sites."}{" "}
        <a href="./safety.html">What happens to your file, and how to check it</a>
      </p>
    </section>
  );
}
