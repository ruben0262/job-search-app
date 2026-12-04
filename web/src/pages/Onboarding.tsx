/** Two screens: your CV, then "Is this right?", the search read from it, to check (2026-12-04; there were four).
 * Which one is the server's answer (`/dashboard`), held back only so a person stays on the CV's screen until they
 * press Next. The rest is asked for where it is used: About you by the bell and the menu's dot, a cover letter by
 * the first "Make my cover letter", alerts at the top of the jobs (`AlertsOffer`). */
import { useState } from "react";

import { welcome } from "../alerts";
import { api, type Schema } from "../api";
import { ThemeToggle } from "../theme";
import { Brand } from "../wheel";
import { Files, useDocuments } from "./DocumentsPage";
import { WordsForm } from "./WordsPage";

/** The two steps, as the bar over each screen names them. */
const STEPS = [["documents", "Your CV"], ["review", "Your search"]] as const;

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
        <ol className="setup-steps" aria-label="Set up your profile">
          {STEPS.map(([key, label], index) => (
            <li key={key} className={index < at ? "done" : index === at ? "now" : ""}
                aria-current={index === at ? "step" : undefined}>
              {label}
            </li>
          ))}
        </ol>
        {current === "documents" ? (
          <>
            <h1>Upload your CV</h1>
            <p className="lede">We read it and fill in your search. Then you see your jobs.</p>
            <Files list={list} only="cv" onChanged={changed} />
            <button type="button" className="main" disabled={!hasCv} onClick={() => setViewing("review")}>
              Next
            </button>
          </>
        ) : (
          <>
            <button type="button" className="back" onClick={() => setViewing("documents")}>← Your CV</button>
            <h1>Is this right?</h1>
            <p className="lede">Read from your CV. Fix anything wrong, then see your jobs.</p>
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
