/** How your CVs and cover letters look: first their photo, which stays on their device, and whether CVs carry it
 * (owner, 2026-12-10: "add the photo above the cv and cover letter"; `photo.tsx`); then the look of each they use,
 * and a sheet to pick another (owner, 2026-11-07), the most popular first, then each job sector with its looks; one
 * look can be in several. Under them, the one colour both are made in (owner, 2026-11-17): every picture is drawn
 * in it.
 *
 * Each picture is the look drawn in abstract shapes, not a document, at a quarter of its size: laid out by
 * the look's own stylesheet, with nothing written in it. Each look is named, and nothing more.
 */
import { type CSSProperties, useCallback, useState } from "react";

import { api, type Schema } from "./api";
import { said as worded, t } from "./i18n";
import { useKept } from "./kept";
import { PhotoPick } from "./photo";
import { Error, Sheet, useAction } from "./ui";

type Templates = Schema<"Templates">;
type Kind = "cv" | "cover";

/** What this card reads, as `kept.ts` keeps it. */
export const TEMPLATES = "/templates";

export function TemplatePicks() {
  const { data, set } = useKept<Templates>(TEMPLATES);
  const [open, setOpen] = useState<Kind | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  if (!data) return <p className="muted small">{t.common.loading}</p>;
  return (
    <>
      <PhotoPick on={data.photo} onTurned={async (on) => {
        const next = await api.put<Templates>("/templates/photo", { on });
        set(() => next);
      }} />
      <p className="small muted">{t.looks.intro}</p>
      <div className="looks">
        {(["cv", "cover"] as const).map((kind) => {
          const shelf = data[kind];
          const chosen = shelf.templates.find((each) => each.id === shelf.chosen);
          return (
            <div key={kind} className="look">
              {chosen ? <Picture html={chosen.picture} /> : null}
              <div className="look-about">
                <span className="small muted">{t.looks.what[kind]}</span>
                <strong className="look-name">{chosen?.name}</strong>
                <button type="button" className="secondary" aria-label={t.looks.change[kind]}
                        onClick={() => {
                          setSaid(null);
                          setOpen(kind);
                        }}>
                  {t.alerts.change}
                </button>
              </div>
            </div>
          );
        })}
      </div>
      <Colours data={data} onPicked={(next) => set(() => next)} />
      {said ? <p className="small" role="status">{said}</p> : null}
      {open ? (
        <Picker kind={open} shelf={data[open]} onClose={() => setOpen(null)}
                onPicked={(next, name) => {
                  set(() => next);
                  setSaid(t.looks.now(open, name));
                  setOpen(null);
                }} />
      ) : null}
    </>
  );
}

/** The colour of both, beside the looks: each look's own, or one of a few that print well and read on white
 * (`libs.templates.COLOURS`). The dot is lit as it is tapped; the pictures follow, drawn in it by the server. */
function Colours({ data, onPicked }: { data: Templates; onPicked: (next: Templates) => void }) {
  // The one tapped, until the server answers: lit at once, not after a round trip.
  const [tapped, setTapped] = useState<string | null | undefined>(undefined);
  const now = tapped === undefined ? data.colour : tapped;
  const pick = useAction(async (id: string | null) => {
    setTapped(id);
    try {
      onPicked(await api.put<Templates>("/templates/colour", { id }));
    } finally {
      setTapped(undefined);
    }
  });
  const choices: [string | null, string, string | undefined][] = [
    [null, t.looks.own, undefined],
    ...data.colours.map((each): [string, string, string] => [each.id, t.looks.colours[each.id] ?? each.name, each.hex]),
  ];
  return (
    <div className="colours">
      <span className="small muted" id="colours-label">
        {t.looks.colour(choices.find(([id]) => id === now)?.[1])}
      </span>
      <div className="swatches" role="radiogroup" aria-labelledby="colours-label">
        {choices.map(([id, name, hex]) => (
          <button key={id ?? "own"} type="button" role="radio" aria-checked={id === now} aria-label={name}
                  title={name} className={hex ? "swatch" : "swatch own"} disabled={pick.busy}
                  style={hex ? { "--swatch": hex } as CSSProperties : undefined}
                  onClick={() => void pick.run(id)} />
        ))}
      </div>
      <Error>{pick.error}</Error>
    </div>
  );
}

function Picker({ kind, shelf, onClose, onPicked }: {
  kind: Kind;
  shelf: Templates[Kind];
  onClose: () => void;
  onPicked: (next: Templates, name: string) => void;
}) {
  const named = new Map(shelf.templates.map((each) => [each.id, each]));
  const pick = useAction(async (id: string) => {
    onPicked(await api.put<Templates>(`/templates/${kind}`, { id }), named.get(id)?.name ?? id);
  });
  return (
    <Sheet title={t.looks.pick[kind]} onClose={onClose}>
      <p className="small muted">{t.looks.tapOne}</p>
      <Error>{pick.error}</Error>
      {shelf.groups.map((group) => (
        <section key={group.title} className="look-group" aria-label={worded(group.title)}>
          <h3>{worded(group.title)}</h3>
          <div className="look-row">
            {group.templates.map((id) => {
              const look = named.get(id);
              const inUse = id === shelf.chosen;
              return look ? (
                <button key={id} type="button" className="look-card" aria-pressed={inUse} disabled={pick.busy}
                        onClick={() => void pick.run(id)}>
                  <Picture html={look.picture} />
                  <span className="look-name">{look.name}{inUse ? <span className="look-on"> · {t.ai.inUse}</span> : null}</span>
                </button>
              ) : null;
            })}
          </div>
        </section>
      ))}
    </Sheet>
  );
}

/** The look, drawn from the shelf already read: the server's own picture of it, never anybody's data,
 * parsed into an `<html>` of its own inside a shadow root. There the look's stylesheet applies exactly as
 * in a page of its own, and the site's cannot reach it (`.picture` stops what it would inherit). Each
 * picture was a frame of its own until 2026-11-08: a document and a request each, ~40 in a sheet, 1-2 s
 * measured on a laptop and 5-10 s as the owner saw it; drawn here, all 39 take ~75 ms. The card around it is the button. */
function Picture({ html }: { html: string }) {
  const draw = useCallback((host: HTMLSpanElement | null) => {
    if (!host) return;
    const page = document.createElement("html");
    page.innerHTML = html;
    (host.shadowRoot ?? host.attachShadow({ mode: "open" })).replaceChildren(page);
  }, [html]);
  return (
    <span className="thumb" aria-hidden="true">
      <span className="picture" ref={draw} />
    </span>
  );
}
