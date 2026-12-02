/**
 * Admin → Storage (owner, 2026-12-02): the room the jobs take in the database and the archive takes on the
 * server's disk, now and day by day, and the archive's copy on a machine on the network. A copy is made by a
 * button or every so many days by itself, checked file by file, and every copy and check is listed.
 */
import { useEffect, useState } from "react";

import { api, type Schema } from "../api";
import { useKept } from "../kept";
import { Error, useAction } from "../ui";
import { LineChart } from "./AdminCountries";

type Report = Schema<"StorageReport">;
type Copy = Schema<"CopyRow">;
type Machine = Schema<"CopyMachine">;

/** Bytes as an operator reads them: "6.1 GB", "412 MB", "96 kB". */
function size(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return "—";
  if (bytes >= 1e9) return `${(bytes / 1e9).toFixed(1)} GB`;
  return bytes >= 1e6 ? `${Math.round(bytes / 1e6)} MB` : `${Math.round(bytes / 1e3)} kB`;
}

/** A chart's value, kept in megabytes so its steps are round: "2 GB" on the axis, "6.1 GB" under the pointer. */
function megabytes(value: number): string {
  return value >= 1000 ? `${(value / 1000).toFixed(value % 1000 ? 1 : 0)} GB` : `${Math.round(value)} MB`;
}

const OUTCOMES: Record<Copy["outcome"], [string, string]> = {
  running: ["Running", "var(--muted)"], ok: ["Every file matches", "var(--score)"],
  differs: ["Files differ", "var(--danger)"], unreachable: ["Machine not reached", "var(--danger)"],
  failed: ["Failed", "var(--danger)"], interrupted: ["Stopped part way", "var(--danger)"],
};
/** Each part of the database's files: its name, what it is for, and its colour; the free room is grey, being
 * room and not data. */
const PARTS: Record<Report["now"]["parts"][number]["part"], [string, string, string]> = {
  texts: ["Job texts", "the postings' words, read to show a job and to match it", "var(--series-1)"],
  features: ["Match features", "what each job's match score is worked out from", "var(--series-2)"],
  rows: ["Job rows", "title, company, place and links: what every list and filter reads", "var(--series-3)"],
  indexes: ["Indexes", "how lists and searches find rows fast; best held in memory", "var(--series-4)"],
  other: ["Everything else", "accounts, alerts, documents and logs", "var(--series-5)"],
  free: ["Free room", "left by jobs moved to the archive; new jobs are written into it", "var(--faint)"],
};
const EVERY: [number, string][] = [[0, "Never by itself"], [1, "Every night"], [7, "Every week"],
  [14, "Every two weeks"], [30, "Every 30 days"]];

export function AdminStorage() {
  const report = useKept<Report>("/admin/storage");
  const data = report.data;
  const running = Boolean(data?.running || data?.copies.some((row) => row.outcome === "running"));

  // While a copy runs, its row is read again every two seconds; otherwise once, as the tab opens.
  useEffect(() => {
    if (!running) return;
    const every = window.setInterval(() => void report.reload(), 2000);
    return () => window.clearInterval(every);
  }, [running]);

  if (!data) {
    return <p className={report.failed ? "error" : "muted"}>{report.failed ? "Could not read the storage." : "Loading…"}</p>;
  }
  const now = data.now;
  const corpusDays = data.days.filter((row) => row.corpus_bytes !== null);
  const recent = now.jobs - now.past_keep;
  const waiting = now.past_keep - now.kept;
  // The jobs' room split by how many there are of each: their rows weigh much the same, so "about".
  const perJob = now.jobs ? now.corpus_bytes / now.jobs : 0;
  const parts = now.parts;
  const files = parts.reduce((sum, row) => sum + row.bytes, 0);
  const free = parts.find((row) => row.part === "free")?.bytes ?? 0;

  return (
    <>
      <h2>The jobs</h2>
      <p className="hint">
        Jobs stay in the database for {now.keep_days} days, then go to the archive: files on the server, kept for
        good.
      </p>
      <dl className="stats">
        <Tile value={recent.toLocaleString()}
              label={`jobs from the last ${now.keep_days} days, about ${size(perJob * recent)}`} />
        <Tile value={waiting.toLocaleString()}
              label={`older jobs waiting for the archive, about ${size(perJob * waiting)}`} />
        <Tile value={size(now.archive_bytes)} label={`archive on the server, ${now.archive_files} daily files`} />
        <Tile value={now.disk_free_bytes === null ? "—" : `${size(now.disk_free_bytes)} free`}
              label={`server disk${now.disk_total_bytes ? ` of ${size(now.disk_total_bytes)}` : ""}`} />
      </dl>
      <p className="small muted">
        {waiting ? "The archive pass moves a batch of the older jobs every harvest run. " : ""}
        {now.kept ? `${now.kept.toLocaleString()} older ones stay because somebody applied or wrote a letter.` : ""}
      </p>

      <h3 style={{ marginTop: "2rem" }}>What the database&apos;s files hold</h3>
      <p className="facts">
        {size(files)} on the disk: {size(files - free)} of data and indexes, and {size(free)} of free room the
        database writes new jobs into before it grows its files again.
      </p>
      <div className="room-bar" role="img"
           aria-label={parts.map((row) => `${PARTS[row.part][0]} ${size(row.bytes)}`).join(", ")}>
        {parts.filter((row) => row.bytes / files > 0.004).map((row) => (
          <span key={row.part} title={`${PARTS[row.part][0]}: ${size(row.bytes)}`}
                style={{ flexGrow: row.bytes, background: PARTS[row.part][2] }} />
        ))}
      </div>
      <div className="table-scroll">
        <table className="room-parts">
          <tbody>
            {parts.map((row) => (
              <tr key={row.part}>
                <td>
                  <span className="room-swatch" style={{ background: PARTS[row.part][2] }} />
                  {PARTS[row.part][0]}
                  <div className="small muted">{PARTS[row.part][1]}</div>
                </td>
                <td className="num">{size(row.bytes)}</td>
                <td className="num muted">{files ? `${Math.round((row.bytes / files) * 100)}%` : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3 style={{ marginTop: "2rem" }}>Jobs in the database, each day</h3>
      {corpusDays.length ? (
        <LineChart label="Jobs in the database" step={1440} what="room taken each day" format={megabytes}
                   starts={corpusDays.map((row) => row.day)}
                   series={[{ key: "corpus", name: "Jobs", color: "var(--series-1)", area: true,
                              values: corpusDays.map((row) => (row.corpus_bytes ?? 0) / 1e6) }]} />
      ) : <p className="muted">Measured from the next harvest run on, once a day.</p>}

      <h3 style={{ marginTop: "2rem" }}>Archive on the server, each day</h3>
      {data.days.length ? (
        <LineChart label="Archive on the server" step={1440} what="room taken each day" format={megabytes}
                   starts={data.days.map((row) => row.day)}
                   series={[{ key: "archive", name: "Archive", color: "var(--series-2)", area: true,
                              values: data.days.map((row) => row.archive_bytes / 1e6) }]} />
      ) : <p className="muted">Nothing has been archived yet.</p>}

      <CopySection data={data} running={running} reload={() => void report.reload()} />
    </>
  );
}

function Tile({ value, label }: { value: string; label: string }) {
  return (
    <div className="stat">
      <dt>{value}</dt>
      <dd>{label}</dd>
    </div>
  );
}

/** Where the archive is copied, whether that machine answers, the two buttons, and every copy and check. */
function CopySection({ data, running, reload }: { data: Report; running: boolean; reload: () => void }) {
  const machine = data.machine;
  const ready = Boolean(machine.host && machine.user && machine.folder);
  const [answer, setAnswer] = useState<string | null | undefined>(undefined);
  const ask = useAction(async () => {
    setAnswer(undefined);
    setAnswer((await api.get<Schema<"MachineAnswer">>("/admin/storage/machine")).problem ?? null);
  });
  useEffect(() => {
    if (ready) void ask.run();
  }, [machine.host, machine.user, machine.port, machine.folder]);

  const save = useAction(async (change: Partial<Machine>) => {
    const next = { host: machine.host, user: machine.user, port: machine.port, folder: machine.folder, ...change };
    if (JSON.stringify(next) === JSON.stringify({ host: machine.host, user: machine.user, port: machine.port,
                                                  folder: machine.folder })) return;
    await api.put("/admin/settings/archive_copy", { value: next });
    reload();
  });
  const saveEvery = useAction(async (days: number) => {
    await api.put("/admin/settings/archive_copy_every_days", { value: days });
    reload();
  });
  const start = useAction(async (kind: "copy" | "check") => {
    await api.post(`/admin/storage/${kind}`);
    reload();
  });

  return (
    <>
      <h2 style={{ marginTop: "2.5rem" }}>Archive copy</h2>
      <p className="hint">
        The archive copied to a Linux machine on your network over SSH. A copy sends the files the machine does not
        have the same of, then checks every file there against the server&apos;s. The files are compressed (xz) and
        copied as they are. Nothing is ever deleted, on the server or there, whether a copy went through or not.
        Today&apos;s file is still being written, so it goes with the next copy.
      </p>

      <div className="admin-filters">
        <div className="filter-grid">
          <label>
            Host
            <input placeholder="192.168.50.40" defaultValue={machine.host}
                   onBlur={(event) => void save.run({ host: event.target.value.trim() })} />
          </label>
          <label>
            User there
            <input placeholder="mahoraga-copy" defaultValue={machine.user}
                   onBlur={(event) => void save.run({ user: event.target.value.trim() })} />
          </label>
          <label>
            SSH port
            <input type="number" min={1} max={65535} defaultValue={machine.port}
                   onBlur={(event) => void save.run({ port: Number(event.target.value) || 22 })} />
          </label>
          <label>
            Folder there
            <input placeholder="/srv/mahoraga-archive" defaultValue={machine.folder}
                   onBlur={(event) => void save.run({ folder: event.target.value.trim() })} />
          </label>
          <label>
            Copied by itself
            <select value={machine.every_days} disabled={saveEvery.busy}
                    onChange={(event) => void saveEvery.run(Number(event.target.value))}>
              {[...new Map([...EVERY, [machine.every_days, `Every ${machine.every_days} days`] as [number, string]])]
                .sort(([a], [b]) => a - b)
                .map(([days, name]) => <option key={days} value={days}>{name}</option>)}
            </select>
          </label>
        </div>
      </div>
      <Error>{save.error ?? saveEvery.error}</Error>

      <p className="facts">
        {!machine.key ? "The server has no key for it yet: deploy/SERVER.md, Archive copy, says how to make one. "
          : !ready ? "Set the machine's host, user and folder. "
            : answer === undefined ? "Asking the machine… "
              : answer === null ? "The machine is on, and its folder can be written to. "
                : `${answer} `}
        {data.last_good ? `Last good copy ${new Date(data.last_good).toLocaleString()}.` : "No good copy yet."}
        {machine.every_days && ready ? " The nightly backup copies by itself when that many days have passed." : ""}
      </p>

      <div className="row" style={{ gap: "0.6rem", margin: "0.8rem 0 1.5rem" }}>
        <button type="button" disabled={!ready || running || start.busy} onClick={() => void start.run("copy")}>
          {running ? "Copying…" : "Copy now"}
        </button>
        <button type="button" className="secondary" disabled={!ready || running || start.busy}
                onClick={() => void start.run("check")}>
          Check the copy
        </button>
        {ready ? (
          <button type="button" className="secondary" disabled={ask.busy} onClick={() => void ask.run()}>
            Ask the machine again
          </button>
        ) : null}
      </div>
      <Error>{start.error ?? ask.error}</Error>

      <h3>Every copy and check</h3>
      {data.copies.length === 0 ? <p className="muted">None yet.</p> : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Started</th><th>What</th><th>Outcome</th><th className="num">Files</th>
                <th className="num">Sent</th><th>Took</th>
              </tr>
            </thead>
            <tbody>
              {data.copies.map((row) => (
                <tr key={row.id}>
                  <td>{new Date(row.started_at).toLocaleString()}</td>
                  <td>
                    {row.kind === "copy" ? "Copy" : "Check"}, {row.by ?? "by itself"}
                    <div className="small muted">{row.target}</div>
                  </td>
                  <td>
                    <span style={{ color: OUTCOMES[row.outcome][1] }}>{OUTCOMES[row.outcome][0]}</span>
                    {row.error ? <div className="small muted">{row.error}</div> : null}
                    {row.differ.length ? (
                      <details className="fold-plain">
                        <summary className="small">{row.differ.length} named</summary>
                        <div className="small muted">{row.differ.join(", ")}</div>
                      </details>
                    ) : null}
                  </td>
                  <td className="num">{row.files.toLocaleString()}</td>
                  <td className="num">
                    {row.kind === "copy" ? `${row.sent_files.toLocaleString()} (${size(row.sent_bytes)})` : "—"}
                  </td>
                  <td>{row.finished_at ? took(row.started_at, row.finished_at) : "…"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

/** How long between two moments: "4 s", "3 min", "1 h 12 min". */
function took(from: string, to: string): string {
  const seconds = Math.max(0, Math.round((new Date(to).getTime() - new Date(from).getTime()) / 1000));
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.round(seconds / 60);
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
}
