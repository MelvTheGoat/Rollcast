import { useCallback, useEffect, useRef, useState } from "react";
import { Client } from "./client.ts";
import type { Explained } from "./engine/change.ts";
import type { Comparison } from "./engine/contact.ts";
import type { Result } from "./engine/forecast.ts";
import type { Mapping } from "./engine/mapping.ts";
import { mergeSettings, type Changes, type Settings } from "./engine/settings.ts";
import { CODE } from "./links.ts";
import { moneyFormat } from "./format.ts";
import { saveBlob } from "./save.ts";
import { ChangePart } from "./steps/ChangePart.tsx";
import { Before } from "./steps/Before.tsx";
import { CheckStep } from "./steps/CheckStep.tsx";
import { FIRST_SAMPLE, FileStep, loadSample } from "./steps/FileStep.tsx";
import { LearnStep } from "./steps/LearnStep.tsx";
import { MatchStep } from "./steps/MatchStep.tsx";
import { ResultStep } from "./steps/ResultStep.tsx";
import { SamplePreview } from "./steps/SamplePreview.tsx";
import { SettingsForm } from "./steps/SettingsForm.tsx";
import { ContactStep } from "./steps/ContactStep.tsx";
import { TakeStep } from "./steps/TakeStep.tsx";
import { TestStep } from "./steps/TestStep.tsx";
import type { Checked, Download, Opened } from "./tool.ts";
import { Top } from "./Top.tsx";

export function App() {
  const client = useRef<Client>(null);
  const [work, setWork] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [opened, setOpened] = useState<Opened | null>(null);
  const [mapping, setMapping] = useState<Mapping | null>(null);
  const [reportDate, setReportDate] = useState("");
  const [checked, setChecked] = useState<Checked | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [explained, setExplained] = useState<Explained | null>(null);
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [isSample, setIsSample] = useState(false);
  const [isOffline, setIsOffline] = useState(false);
  const [goTo, setGoTo] = useState<string | null>(null);
  /** Only the newest job may change the page. */
  const newest = useRef(0);

  const run = useCallback(async (text: string, job: (tool: Client, isNew: () => boolean) => Promise<void>) => {
    const mine = ++newest.current;
    const isNew = (): boolean => mine === newest.current;
    setWork(text);
    setError(null);
    try {
      client.current ??= new Client();
      await job(client.current, isNew);
    } catch (problem) {
      if (isNew()) setError((problem as Error).message);
    } finally {
      if (isNew()) setWork(null);
    }
  }, []);

  // Bring the next step into view once it is on the page.
  useEffect(() => {
    if (!goTo) return;
    const title = document.getElementById(goTo);
    title?.setAttribute("tabindex", "-1");
    title?.focus({ preventScroll: true });
    title?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [goTo]);

  useEffect(() => {
    if (!import.meta.env.PROD || !("serviceWorker" in navigator)) return;
    void navigator.serviceWorker.register("./offline.js").catch(() => undefined);
    void navigator.serviceWorker.ready.then(() => {
      setIsOffline(true);
    });
  }, []);

  const open = (file: File, fromSample = false): void => {
    setIsSample(fromSample);
    setOpened(null);
    setChecked(null);
    setResult(null);
    setComparison(null);
    setExplained(null);
    setSettings(null);
    setReportDate("");
    setGoTo(null);
    void run(`Reading ${file.name}`, async (tool, isNew) => {
      const answer = await tool.ask("open", { file }, (share) => {
        if (isNew()) setWork(`Reading ${file.name}, ${Math.round(share * 100)}%`);
      });
      if (!isNew()) return;
      setOpened(answer);
      setMapping(answer.mapping);
      setGoTo("match-title");
    });
  };

  const check = (): void => {
    if (!mapping) return;
    setResult(null);
    setComparison(null);
    setExplained(null);
    setGoTo(null);
    void run("Checking your loans", async (tool, isNew) => {
      const answer = await tool.ask("check", { mapping, reportDate: reportDate || null, settings: null });
      if (!isNew()) return;
      setChecked(answer);
      setSettings(answer.settings);
      setGoTo("check-title");
      if (!answer.canGoOn || answer.needsMoves) return;
      setWork("Learning from your loans and testing the forecast");
      const forecast = await tool.ask("forecast", { settings: answer.settings });
      if (isNew()) setResult(forecast);
    });
  };

  const forecast = (next: Settings): void => {
    setSettings(next);
    void run("Making the forecast", async (tool, isNew) => {
      const answer = await tool.ask("forecast", { settings: next });
      if (!isNew()) return;
      setSettings(answer.settings);
      setResult(answer);
      setExplained(null);
    });
  };

  const loadSettings = async (file: File): Promise<void> => {
    if (!checked) return;
    try {
      forecast(mergeSettings(JSON.parse(await file.text()) as Changes, checked.settings.time_step));
    } catch (problem) {
      setError(`These settings cannot be used. ${(problem as Error).message}`);
    }
  };

  const download = (kind: Download, name: string): void => {
    void run("Making your file", async (tool) => {
      saveBlob(await tool.ask("download", { kind }), name);
    });
  };

  const explain = (): void => {
    void run("Comparing with the last snapshot", async (tool, isNew) => {
      const answer = await tool.ask("explain", {});
      if (isNew()) setExplained(answer);
    });
  };

  const split = (oneIn: number): void => {
    void run("Making the two groups", async (tool) => {
      saveBlob(await tool.ask("split", { oneIn }), `rollcast-groups-${result?.book.report_date ?? ""}.csv`);
    });
  };

  const measure = (file: File): void => {
    setComparison(null);
    void run("Comparing the two groups", async (tool, isNew) => {
      const answer = await tool.ask("measure", { file });
      if (isNew()) setComparison(answer);
    });
  };

  const openSample = async (name: string): Promise<void> => {
    try {
      open(await loadSample(name), true);
    } catch (problem) {
      setError((problem as Error).message);
    }
  };

  const isBusy = work !== null;
  const money = moneyFormat(result?.book.currency ?? null);
  const needsMoves = checked?.needsMoves ?? false;

  return (
    <>
      <Top here="tool" />
      <main>
        <div className="dark hero">
          <div>
            <h1>Know what your loans will pay you</h1>
            <p className="lead screen-only">
              Give it your loan file. It forecasts cash, defaults, losses and the provision, and tests itself on your own past
              months. It is free and open.
            </p>
            <FileStep busy={isBusy} isOffline={isOffline} onFile={open} onSample={(name) => void openSample(name)} />
          </div>
          {!opened && <SamplePreview busy={isBusy} onOpen={() => void openSample(FIRST_SAMPLE)} />}
        </div>
        <div className="sheet">
          {!opened && <Before />}
          {opened && mapping && (
            <MatchStep
              opened={opened}
              mapping={mapping}
              reportDate={reportDate}
              busy={isBusy}
              onMapping={setMapping}
              onReportDate={setReportDate}
              onGo={check}
            />
          )}
          {result && (
          <nav className="jump phone-only" aria-label="Steps">
            <a href="#check-title">Your file</a>
            <a href="#test-title">Past test</a>
            <a href="#result-title">Forecast</a>
            <a href="#take-title">Save</a>
          </nav>
        )}
        {checked && isSample && <p className="note sample">Sample data. These loans are made up.</p>}
          {checked && <CheckStep checked={checked} money={money} />}
          {checked?.canGoOn && settings && (
            <section aria-label="Settings" className="screen-only">
              {needsMoves && !result && (
                <p className="note">
                  Three snapshots or more are needed to learn from your loans. This file has {checked.snapshots}. You can still
                  forecast with your own numbers: how many loans out of 100 move from one group to the next.
                </p>
              )}
              <details open={needsMoves && !result}>
                <summary>Settings: provision rules, recoveries, late bands, built-in model and your own table of moves</summary>
                <SettingsForm
                  key={JSON.stringify([settings.typed_moves, settings.built_in_model, settings.late_bands, settings.provision])}
                  settings={settings}
                  needsMoves={needsMoves}
                  busy={isBusy}
                  onUse={forecast}
                />
                <p>
                  <label>
                    Or use a settings file you saved before:{" "}
                    <input
                      type="file"
                      accept=".json"
                      onChange={(event) => {
                        const file = event.target.files?.[0];
                        if (file) void loadSettings(file);
                      }}
                    />
                  </label>
                </p>
              </details>
            </section>
          )}
          {result && settings && (
            <div className={isBusy ? "waiting" : undefined}>
              <LearnStep result={result} />
              <TestStep result={result} money={money} />
              <ResultStep result={result} settings={settings} money={money} onChange={forecast} />
              {result.book.snapshots > 1 && (
                <ChangePart explained={explained} busy={isBusy} money={money} onExplain={explain} />
              )}
              <TakeStep busy={isBusy} onDownload={download} />
              <ContactStep
                late={result.late_loans.length}
                comparison={comparison}
                busy={isBusy}
                money={money}
                onSplit={split}
                onMeasure={measure}
              />
            </div>
          )}
        </div>
      </main>
      <div className="status" role="status" aria-live="polite">
        {work && <p>{work} …</p>}
      </div>
      <div role="alert">
        {error && (
          <p className="error">
            {error}{" "}
            <button
              type="button"
              onClick={() => {
                setError(null);
              }}
            >
              Close
            </button>
          </p>
        )}
      </div>
      <footer className="dark">
        <p>
          This is not investment, legal or accounting advice. You and your accountant own the final provision. The method is
          written down in <a href={`${CODE}/blob/main/docs/how-it-works.md`}>how it works</a>.
        </p>
        <p>
          No tracking, no cookies, no sign-up. <a href="./safety.html">How your file is kept safe</a>. Cost to run this site each month: 0.
        </p>
      </footer>
    </>
  );
}
