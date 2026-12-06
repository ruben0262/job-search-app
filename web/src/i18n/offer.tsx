/** Where a person picks the language, and where they are offered one (owner, 2026-12-05: "a clear way for
 * people to see to translate the page ... if the site senses where the user opens the site, either hungary then
 * hungarian ... otherwise english"). */
import { useState } from "react";

import { LANGUAGES, NAMES, OFFERS, choose, keep, lang, suggested, t, type Language } from "./index";

/** The languages, the one being read chosen. `compact`: by their short names, for a bar with little room. */
export function LanguagePicker({ compact = false }: { compact?: boolean }) {
  return (
    <select className={compact ? "language-picker compact" : "language-picker"} value={lang}
            aria-label={t.language.label} title={t.language.label}
            onChange={(event) => choose(event.target.value as Language)}>
      {LANGUAGES.map((language) => (
        <option key={language} value={language}>{compact ? language.toUpperCase() : NAMES[language]}</option>
      ))}
    </select>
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
