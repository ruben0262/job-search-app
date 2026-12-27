# web — React + TypeScript SPA

**Built 2026-07-28** (Phase 3 step 12), after the API stopped moving. Building it first would have
meant building the product twice, and every form here is a form against a settled endpoint.

```bash
npm install
npm run dev      # proxies /auth, /onboarding, ... to a local API on :8000
npm run types    # regenerate openapi.json + src/api-types.ts after an API change
npm run build    # tsc --noEmit, then vite build
```

## Shape

| File | What it owns |
|---|---|
| `src/api.ts` | every request, the single-flight refresh, and `Schema<"Name">` for the generated types |
| `src/App.tsx` | routing, the frame (the bar up top, the menu, the page), and where a signed-in user belongs |
| `src/places.tsx` | the places, the picture of each, and the four a phone's bar holds before More (Jobs, Saved, Applied, Docs) |
| `src/menu.tsx` | the menu, one at every size: a phone's bar and its More sheet, a tablet's rail, a laptop's sidebar; Help and support, Discord, Settings and the theme at its foot |
| `src/help.tsx` | Help and support, a page of its own: the quick answers and the ways to reach a person |
| `src/landing/` | the landing page, and the job card that works on it (`Demo.tsx`) |
| `src/wheel.tsx` | the wheel, drawn once: the landing's halo, the sign-in art, the brand's mark |
| `src/pages/Onboarding.tsx` | the two screens: your CV, then "Is this right?", the search read off it, whose button opens the jobs |
| `src/pages/{Jobs,Bookmarks,Words,Documents,Settings}Page.tsx` | the places after signup; Add a job opens from the head of Jobs |
| `src/documents.tsx` | a CV or cover letter for a job: start it, ask for the file it is written from if there is none, show it being made, hand over the PDF |
| `src/pages/AlertsPage.tsx` | the person's named alerts: made, changed, switched off, and what each found |
| `src/alerts.tsx`, `src/push.ts`, `public/sw.js` | where an alert reaches somebody, set up inside the alert (`AlertsPage`'s form): this phone's or browser's notifications, asked for as an alert sending to them is saved or switched on, and Telegram through their own bot, with a test of each |
| `src/install.tsx`, `public/manifest.webmanifest` | the site as an app on a phone's home screen: the browser's offer kept from the first moment, and a phone asked once a visit until the app is on it (Chrome on Android tells by `related_applications`; an iPhone's browser cannot, and asks), with "Get the app" first in More; the icons are `branding/build.py`'s |
| `src/ui.tsx` | the pieces every page needs: word chips, the type-to-pick box, the upload button, errors, `useAutosave`, which every form keeps itself with (no Save buttons), and the two things over a page: `Sheet` (a panel down the right, rising from the foot on a phone, its title and its finishing buttons fixed) and `Prompt` (a question only for what cannot be taken back) |

## Look

**Graphite, white and one purple** (owner, 2026-11-06: concept C of three, in a flat "galaxy" purple).
The purple is `--accent` in `styles.css`, said once; small purple text on graphite takes a lighter shade
of it (`--accent-text`) to stay readable. Green and red keep the one meaning each — a word that finds
jobs or hides them, and red an error — which is why they read instantly. Everything structural is a
step on one ramp of the ink colour. Banners are told apart by a left rule and their words rather than by a
fill, because three coloured blocks on one page is a traffic light nobody reads.

**No containers on the two pages that ask something of you.** The onboarding wizard and the
overview are title, one line of context, the one thing to do, and then the quiet detail — a box
drawn around a question competes with the question. The overview was three bordered panels of equal
weight until 2026-07-28, which made "process your documents" look exactly like the delivery
settings; the panels remain where a page genuinely holds several unrelated things (the feed, the
privacy disclosure, the settings forms).

**Light by default, dark by choice** (owner, 2026-12-27; dark was the default from 2026-07-30). The landing page
and the app are one design (`landing.css` reads `styles.css`'s tokens), and light is the default regardless of the
system preference. The toggle offers dark, an equivalent inverse, grows it from the button as a circle, and the
choice sticks.

**The attribute is set before first paint** by a snippet in `index.html`, not by a React effect. An
effect runs after the first frame, so a dark-mode viewer would see one white flash on every load.

Colour changes take 0.25 s, one duration, because different speeds on one page read as jitter; movement
eases out fast and settles (`--out`), or springs a little past (`--spring`). A route rises in once.
`prefers-reduced-motion` turns all of it off. No frost in the signed-in app (owner, 2026-12-03): its bars, menu,
dialogs and toasts are solid, and nothing glows. A blur behind a moving element is drawn again every frame.
Nothing is asked in a box over the page that can be asked in its place (2026-12-04): what a file is, a sign-in to
an AI account, whether they applied. The browser's own `confirm` is never used.
**Scroll and pointer effects write to the element that moves, never a CSS variable on a page-wide element:**
one on the landing's root restyled every element under it on every frame (96% of a laptop's frames late,
2026-11-06). Animate `transform` and `opacity`; a `backdrop-filter` on an element also makes it the box its
fixed children are placed against, which once moved the phone's tab bar.

**Sizes.** By the window, never the device (`styles.css`, "the app's frame"): under 600px an app's bar at the foot,
four places and More, each a picture over its word, and the wheel, the page's name and the bell up top; 600 to
1023px, and any screen under 500px tall, a rail of every place down the left; from 1024px a sidebar, every place
by its name. Notches, home bars and gesture bars are kept clear of with `env(safe-area-inset-*)`.
A tap shows no box of the phone's own (`-webkit-tap-highlight-color`), and a box under 16px makes an iPhone
zoom in on it, so none is. The landing's hero follows the screen's height as well as its width, so a
phone on its side shows the title and a 720px-tall laptop the buttons. Checked at 23 widths from 320 to
2560px and five short screens (`tests/test_e2e_site.py` keeps the edge and the bars honest).

**No component library and no router.** This is a wizard of two screens and a dozen places: `react-router` would be
more configuration than routing, and a component library would be a build-time dependency and a lot
of generated markup for markup that is already written. What the site loads: `react`, `react-dom`, Stripe's
loader, and no font: everything, titles too, is in the device's own letters (Inter left the site on 2026-12-03,
Sora and the typewriter face for labels on 2026-12-07; both packages stay for `branding/build.py`'s brand-kit
pictures). 108 kB of gzipped script and 15 kB of style (2026-11-06).

**The address is the page, through the browser's history** (`route.ts`, since 2026-11-21: `/jobs`, not `/#/jobs`;
the server gives the one page for any of them). Whatever is open over a page is a step of it too, so Back closes
that first, as a phone's own apps do (2026-12-04).

## Two rules worth keeping

**Nothing here re-derives a server rule.** Which onboarding screen you are on, what your account
needs next and whether an AI can write for you all come from `GET /dashboard`. Those rules exist
once, in `libs/onboarding` and `services/api`, and a second copy here would be the one that goes
stale — the first symptom being a user stuck on a page they have already finished.

**One refresh at a time.** A dashboard load fires several requests; if each refreshed on its own
401, the second would replay a token the first had rotated, and the server treats a replayed
refresh token as theft and kills the whole session family. `src/api.ts` shares one promise.

## What is already decided

- **React + TypeScript** (decided 2026-07-26). The backend stays Python — the CPU-bound part is
  already offloaded to the Rust TEI embedder, so the "switch languages for speed" argument does
  not apply (`SAAS_PLATFORM_PLAN.md` §3).
- **Cloudflare Pages, on a subdomain of the owner's domain** (decision D7). The API is reached
  through a Cloudflare Tunnel, so the VPS needs **no open inbound ports**. Free tier covers this
  scale and it reuses existing Cloudflare experience.
- **The API client is generated from the OpenAPI spec FastAPI already produces — never
  hand-written** (`CODE_STRUCTURE.md` §8). The point is that frontend and backend *cannot* drift:
  a changed response shape becomes a TypeScript compile error rather than a runtime `undefined`
  in production. The same generator run types the config form, so `libs/contracts/config.py`
  stays the single definition behind both server validation and form fields.
  Commit the generated client so CI can diff it — an unexpected diff means someone changed a
  contract without meaning to.
- Wire the generator at **Phase 3**, when the API surface first stabilises. Generating against a
  churning API means regenerating constantly for no benefit.

**All of the above shipped as decided.** `openapi.json` and `src/api-types.ts` are committed, and the
contract gate regenerates and diffs them. **Every response the site reads is generated, too**
(2026-10-29). A handler returning a bare `dict` is an untyped object to the generator, and that is
how the place pickers rendered empty for two months: a hand-written view of a field the server had
stopped sending. So every endpoint a page reads declares a `response_model`, and the page reads
`Schema<"Name">`: a field the server drops fails `tsc`, not the page.

Restart blast radius: none (static).
