/** Where a person picks the language, and where they are offered one (owner, 2026-12-05: "a clear way for
 * people to see to translate the page ... if the site senses where the user opens the site, either hungary then
 * hungarian ... otherwise english"). */
import { useState } from "react";

import { LANGUAGES, NAMES, OFFERS, choose, keep, lang, suggested, t, type Language } from "./index";

/** The languages, the one being read chosen: a pill of the picture for translating and the language's name, or
 * its two letters in a bar with little room (owner, 2026-12-07: "the language integration looks terrible"). The
 * browser's own list lies unseen over it, so a tap opens a phone's own picker, each language named in its words. */
export function LanguagePicker({ compact = false }: { compact?: boolean }) {
  return (
    <label className={compact ? "language-picker compact" : "language-picker"} title={t.language.label}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M4.5 5.5h10M9.5 3.5v2M6.5 9.5c1.6 2.6 3.6 4.2 6 5M12.5 5.5c-.6 4-3.1 7.4-7.5 9.5M13 20.5l4-9 4 9M14.4 17.5h5.2" />
      </svg>
      <span aria-hidden="true">{compact ? lang.toUpperCase() : NAMES[lang]}</span>
      <select value={lang} aria-label={t.language.label} onChange={(event) => choose(event.target.value as Language)}>
        {LANGUAGES.map((language) => <option key={language} value={language} lang={language}>{NAMES[language]}</option>)}
      </select>
    </label>
  );
}

/** The language of the browser or the country, offered once in its own words to somebody who has never chosen
 * one, over whatever page they opened: a card, never a wall. Either answer is kept, so it is not asked again. */
export function LanguageOffer() {
  const [offer, setOffer] = useState(suggested);
  if (!offer) return null;
  const { line, yes } = OFFERS[offer];
  return (
    <div className="language-offer" role="dialog" aria-label={line} lang={offer}>
      <p>{line}</p>
      <div className="row">
        <button type="button" className="small" onClick={() => choose(offer)}>{yes}</button>
        <button type="button" className="secondary small" lang={lang}
                onClick={() => {
                  keep();
                  setOffer(null);
                }}>{NAMES[lang]}</button>
      </div>
    </div>
  );
}
