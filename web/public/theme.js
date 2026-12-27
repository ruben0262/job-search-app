// Loaded by `index.html` in its head, before anything is drawn.
(function () {
  // Light is the default (owner, 2026-12-27); dark is a choice, kept under the same key `theme.tsx` writes.
  var choice = "light";
  try {
    if (localStorage.getItem("theme") === "dark") choice = "dark";
  } catch (e) {
    /* Private mode, or storage disabled: nothing can have been kept. */
  }
  document.documentElement.setAttribute("data-theme", choice);
  try {
    // A visitor's landing page is a file of its own (`src/App.tsx`), named by the page itself: asked for
    // now, beside the site's script. Nobody was signed in here if the mark `src/session.ts` keeps is absent.
    var landing = document.querySelector('meta[name="landing"]');
    if (landing && localStorage.getItem("signed-in") === null) {
      var ask = document.createElement("link");
      ask.rel = "modulepreload";
      ask.href = landing.content;
      document.head.appendChild(ask);
    }
  } catch (e) {
    /* As above: the site's script asks for it a moment later. */
  }
  try {
    // The words of the language the page is read in, other than English (`src/i18n/index.ts` picks it the same
    // way: the address, then the choice kept), asked for now rather than after the site's script.
    var words = document.querySelector('meta[name="words-' + location.pathname.split("/")[1] + '"]')
      || document.querySelector('meta[name="words-' + localStorage.getItem("language") + '"]');
    if (words) {
      var read = document.createElement("link");
      read.rel = "modulepreload";
      read.href = words.content;
      document.head.appendChild(read);
    }
  } catch (e) {
    /* As above. */
  }
})();
