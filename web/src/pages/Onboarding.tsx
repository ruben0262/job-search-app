/** Two screens: your CV, then "Is this right?", the search read from it, to check (2026-12-04; there were four).
 * Under the CV, their photo for CVs, in sight but never asked for (owner, 2026-12-10; `photo.tsx`).
 * Which one is the server's answer (`/dashboard`), held back only so a person stays on the CV's screen until they
 * press Next. The rest is asked for where it is used: About you by the bell and the menu's dot, a cover letter by
 * the first "Make my cover letter", alerts at the top of the jobs (`AlertsOffer`). */
import { useState } from "react";

import { welcome } from "../alerts";
import { api, type Schema } from "../api";
import { t } from "../i18n";
import { keep } from "../kept";
import { PhotoOffer } from "../photo";
import { TEMPLATES } from "../templates";
import { ThemeToggle } from "../theme";
import { Brand } from "../wheel";
import { Files, useDocuments } from "./DocumentsPage";
import { WordsForm } from "./WordsPage";

/** The two steps, as the bar over each screen names them. */
const STEPS = (["documents", "review"] as const).map((key) => [key, t.setup.steps[key]] as const);

export function Onboarding({ state, onChanged }: {
  state: Schema<"OnboardingSteps">;
  onChanged: () => void;
}) {
  const [viewing, setViewing] = useState<string | null>(null);
  const current = viewing ?? state.next_page ?? "review";
  const { list, reload } = useDocuments();

  /** A file was saved on the first screen: stay there, with the server's state read again. */
  const changed = () => {
    setViewing("documents");
    void reload();
    onChanged();
  };
  // The server's rule for "this screen is done", not a second one made up here.
  const hasCv = state.pages.find((page) => page.key === "documents")?.complete ?? false;
  const at = current === "documents" ? 0 : 1;

  return (
    <main className="wizard">
      {/* The name, not a link: nothing is open to them until this is done. The theme, as on every page
          (2026-11-01): the menu's switch is not here yet. */}
      <header className="shell-top">
        <Brand />
        <ThemeToggle />
      </header>

      <div className="step page-in" key={current}>
        <ol className="setup-steps" aria-label={t.setup.title}>
          {STEPS.map(([key, label], index) => (
            <li key={key} className={index < at ? "done" : index === at ? "now" : ""}
                aria-current={index === at ? "step" : undefined}>
              {label}
            </li>
          ))}
        </ol>
        {current === "documents" ? (
          <>
            <h1>{t.setup.upload}</h1>
            <p className="lede">{t.setup.uploadLede}</p>
            <Files list={list} only="cv" onChanged={changed} />
            <PhotoOffer onTurned={async (on) => {
              keep(TEMPLATES, await api.put<Schema<"Templates">>("/templates/photo", { on }));
            }} />
            <button type="button" className="main" disabled={!hasCv} onClick={() => setViewing("review")}>
              {t.setup.next}
            </button>
          </>
        ) : (
          <>
            <button type="button" className="back" onClick={() => setViewing("documents")}>{t.setup.backToCv}</button>
            <h1>{t.setup.right}</h1>
            <p className="lede">{t.setup.rightLede}</p>
            <WordsForm withName onFinish={async () => {
              await api.post("/onboarding/complete");
              welcome();
              onChanged();
            }} />
          </>
        )}
      </div>
    </main>
  );
}
