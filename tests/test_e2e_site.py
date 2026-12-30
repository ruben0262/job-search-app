"""A new person, end to end, on the real built site: sign up, open the emailed link, the three onboarding
screens, their jobs with why each one is there, and a CV that downloads as a PDF; and the free plan, a week
behind with the way to a membership wherever it is missed.

Headless Chromium drives `web/dist`, served by the real API on a real MongoDB, with the real docgen
worker beside it rendering through the real Chrome. Only the outside world is faked: the email is
printed instead of sent, nothing here can reach Telegram or an AI — an instant CV needs neither — and
Stripe's part is played by writing what its webhook would (`tests/test_billing.py` tests that part, and
`tests/test_billing_stripe.py` Stripe itself).

And the same build with no API behind it, which needs no database: the first screen anybody sees.
"""
from __future__ import annotations

import os
import pathlib
import re
import socket
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse, urlsplit

import pytest

DIST = pathlib.Path(__file__).resolve().parents[1] / "web" / "dist"
CHROME = os.environ.get("CHROME_BIN", "")

pytestmark = pytest.mark.skipif(
    not (os.path.exists(CHROME) and (DIST / "index.html").exists()),
    reason="needs CHROME_BIN and the built site (npm --prefix web run build)")
sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

# Two jobs their CV's title matches, and one it does not.
TITLES = ("Backend Engineer", "Senior Backend Engineer", "Registered Nurse")
# The green words' box, by its label: what a person adds to find jobs (My search, setting up's second screen).
WANT = "Keywords I want"
# A cover letter of theirs, uploaded as one.
LETTER = """Dear hiring team,

I have spent eight years building backend systems in Python and Postgres, most recently running the payments
service at a Berlin company that grew from ten thousand to two million customers while I was there. I would
like to bring that experience to your team.

Kind regards,
Jordan Ellery"""

CV = """Jordan Ellery
jordan.ellery@example.com | Berlin, Germany | linkedin.com/in/jordanellery

EXPERIENCE
Backend Engineer, Northwind    2021 - Present
- Built the billing service in Python and Postgres
- Cut checkout latency to 40ms at p99

Software Engineer, Contoso    2018 - 2021
- Moved the payments API to Go

LANGUAGES
English (native), German (B2)
"""
# How long a toast stays (`web/src/toast.tsx`).
TOAST_MS = 8000
IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 "
          "(KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")
# An iPad's Safari, which says it is a Mac, and is told apart by its touch screen.
IPAD = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) "
        "Version/18.0 Safari/605.1.15")
# What every browser here is opened with: less motion asked for, which switches off every animation and
# transition of the site (`web/src/styles.css`). A screen comes in over 600 ms and the driver waits for a
# thing to stand still before it clicks it: setting up took 7 s with motion and 1.8 s without, the server's
# part of it 0.15 s. A test of what moves opens its browser without this, and says so.
STILL = {"reduced_motion": "reduce"}


@pytest.fixture()
def built() -> pathlib.Path:
    """`web/dist`, refused when older than its sources. A walk of an old build tests code that is not
    there, and CLAUDE.md §7 runs pytest before the build: so that fails here, loudly."""
    web, built_at = DIST.parent, (DIST / "index.html").stat().st_mtime
    newer = [path for path in (*(web / "src").rglob("*"), *(web / "public").rglob("*"), web / "index.html")
             if path.is_file() and path.stat().st_mtime > built_at]
    assert not newer, f"web/dist is older than {newer[0]} — run `npm --prefix web run build` first"
    return DIST


@pytest.fixture()
def site(monkeypatch, built, db):
    """The API and the site on a free port, the docgen worker on a thread, and the three jobs."""
    os.environ.setdefault("ACCESS_TOKEN_SECRET", "test-" + "x" * 40)
    from fastapi.staticfiles import StaticFiles

    from libs.mail import ConsoleSender
    from libs.secrets import generate_key
    from services.api import deps
    from services.api.app import app

    monkeypatch.setenv("DISABLE_RATE_LIMIT", "1")
    # As the deployed API has it (compose will not start one without): it seals the push key.
    monkeypatch.setenv("SECRETS_KEK", f"k1:{generate_key()}")
    # Never Stripe from here: its form would be fetched from Stripe for every walk.
    for name in ("STRIPE_SECRET_KEY", "STRIPE_PUBLISHABLE_KEY", "STRIPE_PRICE_ID", "STRIPE_WEBHOOK_SECRET"):
        monkeypatch.delenv(name, raising=False)
    run = uuid.uuid4().hex[:8]
    ids = _jobs(db, run, TITLES)
    app.dependency_overrides[deps.get_mailer] = ConsoleSender
    app.mount("/", StaticFiles(directory=built, html=True), name="e2e-site")
    # Its pages, each told the address it was asked at (`page_routes`), from the same build.
    monkeypatch.setenv("WEB_DIR", str(built))
    base, stop = _serve(app, monkeypatch)
    try:
        yield base, f"jordan.{run}@example.com", ids
    finally:
        stop()
        app.router.routes[:] = [route for route in app.router.routes
                                if getattr(route, "name", None) != "e2e-site"]
        app.dependency_overrides.clear()


def test_a_new_person_goes_from_sign_up_to_their_jobs(site, capsys):
    base, email, ids = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        # A phone first: the site is built for one.
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        _a_photo_while_setting_up(page, email)
        _onboard(page)

        # Their jobs: the two that match, each saying why, and not the one that does not. The tab says the
        # site's name alone from here (owner, 2026-11-25), not what a search result says.
        expect(page.get_by_role("heading", name="2 jobs match your keywords")).to_be_visible()
        expect(page).to_have_title("Mahoraga")
        cards = page.locator("article.job-card")
        expect(cards).to_have_count(2)
        for title in TITLES[:2]:
            card = cards.filter(has=page.get_by_role("button", name=title, exact=True))
            expect(card.locator(".why")).to_have_text("Your words: backend engineer")
        expect(page.get_by_text(TITLES[2])).to_have_count(0)

        # No AI account of their own yet: the buttons are there all the same (owner, 2026-11-10), once its
        # posting is opened (owner, 2026-12-05), and one asks for an account there and then.
        _applying(page, cards.first)
        expect(cards.first.get_by_role("button", name="Make my CV")).to_be_visible()
        _the_account_asked_for_at_its_button(page, cards.first)

        _bookmarks(page)
        _marks(page)
        _alert_links(page, base, ids)
        _alerts_on_an_iphone(browser, page, base)
        _more(page, base)
        browser.close()


def test_a_server_that_does_not_answer_is_said_out_loud_and_tried_again(built):
    """The site's first question is `/dashboard`. Any answer but a 401 used to be dropped, so the page
    said "Loading…" forever: what running the site with no API behind it looked like (2026-10-29)."""
    status = {"/dashboard": 500}

    def answer(route) -> None:
        path = urlparse(route.request.url).path
        if path in ("/dashboard", "/auth/refresh"):
            route.fulfill(status=status.get(path, 401), json={"detail": "no"})
        elif (file := built / (path.lstrip("/") or "index.html")).is_file():
            route.fulfill(path=file)
        else:
            route.fulfill(status=404)

    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_page(**STILL)
        page.route("http://site.test/**", answer)
        page.goto("http://site.test/")
        expect(page.get_by_text("Mahoraga can't be reached right now.")).to_be_visible()
        expect(page.get_by_text("The server answered 500.")).to_be_visible()

        status["/dashboard"] = 401  # back, and signed out
        page.get_by_role("button", name="Try again").click()
        expect(page.locator("h1")).to_be_visible()
        browser.close()


def test_a_first_visit_is_light_and_the_theme_somebody_picks_stays(site):
    """Owner, 2026-12-27: light when somebody first visits, whatever their device is set to, "and if the users
    switch it, then it can stay that way": on their next visit, and on the site's other pages."""
    base, _, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        context = browser.new_context(**STILL, viewport={"width": 1280, "height": 800}, color_scheme="dark")
        for path, theme, other in (("/", "light", "dark"), ("/", "dark", "light"),
                                   ("/signin", "light", "dark")):
            page = context.new_page()
            page.goto(f"{base}{path}")
            expect(page.locator("html")).to_have_attribute("data-theme", theme)
            page.get_by_role("button", name=f"Switch to {other} mode").first.click()
            expect(page.locator("html")).to_have_attribute("data-theme", other)
            page.reload()
            expect(page.get_by_role("button", name=f"Switch to {theme} mode").first).to_be_visible()
            expect(page.locator("html")).to_have_attribute("data-theme", other)
            page.close()
        browser.close()


def test_the_theme_button_is_on_every_page_and_switches_the_theme(site, capsys):
    """Asked for on every page, the signed-out ones and onboarding included (2026-11-01): the landing page
    had none."""
    base, email, _ = site

    def check(page) -> None:
        button = page.get_by_role("button", name=re.compile(r"^Switch to (light|dark) mode$"))
        expect(button).to_be_visible()
        theme = page.evaluate("document.documentElement.dataset.theme")
        button.click()
        expect(page.locator("html")).not_to_have_attribute("data-theme", theme or "")

    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        for viewport in ({"width": 1280, "height": 800}, {"width": 390, "height": 844}):
            page = browser.new_context(**STILL, viewport=viewport).new_page()
            for route in ("", "signin", "signup", "forgot"):
                page.goto(f"{base}/#/{route}")
                check(page)
            page.close()

        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        check(page)
        page.goto(f"{base}/#/upgrade")
        expect(page.get_by_role("heading", name="You're a member")).to_be_visible()
        check(page)
        page.goto(f"{base}/#/")
        _onboard(page)
        # Signed in on a phone, the theme is Light and Dark in the account's sheet, the one in use pressed
        # (owner, 2026-12-11), and the phone's own bars take the page's colour with it. A press on the one in
        # use leaves it.
        page.get_by_role("button", name="Account", exact=True).click()
        theme = page.get_by_role("dialog", name="Account").get_by_role("group", name="Theme")
        light, dark = (theme.get_by_role("button", name=name) for name in ("Light", "Dark"))
        expect(light).to_have_attribute("aria-pressed", "true")
        expect(page.locator('meta[name="theme-color"]')).to_have_attribute("content", "#f5f6f8")
        dark.click()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        expect(dark).to_have_attribute("aria-pressed", "true")
        expect(light).to_have_attribute("aria-pressed", "false")
        expect(page.locator('meta[name="theme-color"]')).to_have_attribute("content", "#0f1013")
        dark.click()
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        page.keyboard.press("Escape")
        # On a laptop, the same at the foot of the sidebar (owner, 2026-12-03).
        page.set_viewport_size({"width": 1280, "height": 800})
        light = page.locator(".menu").get_by_role("group", name="Theme").get_by_role("button", name="Light")
        expect(light).to_be_visible()
        expect(light).to_have_attribute("aria-pressed", "false")
        light.click()
        expect(page.locator("html")).to_have_attribute("data-theme", "light")
        expect(light).to_have_attribute("aria-pressed", "true")
        browser.close()


# Endless loops the compositor draws alone: anything else is laid out or painted again on every frame.
COMPOSITED = {"opacity", "transform", "translate", "scale", "rotate", "offset", "easing", "composite",
              "computedOffset"}


def test_what_moves_on_a_phone_is_drawn_by_the_compositor_and_only_while_it_is_seen(site, capsys):
    """Owner, 2026-11-18: "lets also optimise all animations so they are super smooth on mobile as well
    everywhere". Measured on a phone at a quarter of a laptop's speed, the landing page at rest kept the page
    busy on loops nobody could see: the step dots far below were half its work, their colour and glow painted
    on every frame, and a bookmark's colour with them. Each endless loop now animates only what the compositor
    draws, and a part's loops wait until it is on the screen. Switching the theme, the colours' fades
    repainted the whole page under the growing circle: during it nothing fades. Shut, the account's sheet goes
    down out of sight, by the compositor and as tall as it was, however it is shut (owner, 2026-12-11: "it
    lags when it closes ... It should always be smooth"): shut by its ×, it was taken away with nothing
    moving, and dragged down it grew as it went and was taken away with its top in sight."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        # With its motion, which is what is looked at here: asked for less, the site has no loop to measure.
        page = browser.new_context(reduced_motion="no-preference", viewport={"width": 390, "height": 844},
                                   has_touch=True, is_mobile=True).new_page()
        page.goto(f"{base}/")
        expect(page.locator("h1")).to_be_visible()
        # Looked at once the last of the page has been drawn, the sources, and its parts have been told which
        # of them are on the screen.
        expect(page.locator("#sources .drift-track").first).to_be_attached()
        page.wait_for_function("""() => document.getAnimations().some((a) =>
          a.effect.target.closest('#how') && a.playState === 'paused')""", timeout=5000)
        loops = page.evaluate("""() => document.getAnimations()
          .filter((a) => a.effect.getTiming().iterations === Infinity)
          .map((a) => [a.animationName, a.playState, Boolean(a.effect.target.closest('#top')),
                       Boolean(a.effect.target.closest('#how')),
                       [...new Set(a.effect.getKeyframes().flatMap(Object.keys))]])""")
        assert loops, "no endless loop on the landing page: this proves nothing"
        painted = {name: sorted(set(keys) - COMPOSITED) for name, *_, keys in loops if set(keys) - COMPOSITED}
        assert painted == {}, f"painted on every frame: {painted}"
        assert {state for _, state, top, _, _ in loops if top} == {"running"}, "the hero stands still"
        assert {state for _, state, _, how, _ in loops if how} == {"paused"}, "How it works runs out of sight"
        page.evaluate("document.getElementById('how').scrollIntoView()")
        # How it works, on the screen: every loop of it running.
        page.wait_for_function("""() => [...new Set(document.getAnimations()
          .filter((a) => a.effect.target.closest('#how')).map((a) => a.playState))].join() === 'running'""",
                               timeout=3000)

        _sign_up(page, base, email, capsys)
        _onboard(page)
        page.get_by_role("dialog", name="Get the Mahoraga app").get_by_role("button", name="Got it").click()
        page.get_by_role("button", name="Account", exact=True).click()
        page.evaluate("""() => { window.fading = new Promise((done) => new MutationObserver((_, watch) => {
            watch.disconnect();
            requestAnimationFrame(() => done(document.getAnimations()
              .filter((a) => a instanceof CSSTransition).map((a) => a.transitionProperty)));
          }).observe(document.documentElement, {attributes: true, attributeFilter: ["data-theme"]})); }""")
        page.get_by_role("dialog", name="Account").get_by_role("button", name="Dark").click()
        assert page.evaluate("window.fading") == [], "the colours faded under the growing circle"
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        expect(page.locator("html")).not_to_have_class(re.compile("theming"))

        bar = page.get_by_role("button", name="Account", exact=True).bounding_box()
        for shut in ("its Close", "a drag"):
            page.evaluate(GOING, [bar["x"] + bar["width"] / 2, bar["y"] + bar["height"] / 2])
            more = page.get_by_role("dialog", name="Account")
            if shut == "its Close":
                height = more.bounding_box()["height"]
                more.get_by_role("button", name="Close").tap()
                # The page under it is the page's at once: going down, the sheet is in nobody's way.
                page.wait_for_function("() => window.went", timeout=5000)
                assert page.evaluate("window.went.under"), "going down, the sheet was in the way of the page"
            else:
                page.get_by_role("button", name="Account", exact=True).tap()
                # Up, where a finger can take it: not while it is still rising from below the screen.
                page.wait_for_function("(sheet) => !sheet.getAnimations().length", arg=more.element_handle())
                height = more.bounding_box()["height"]
                _drag(page, more, 844)
            page.wait_for_function("() => window.went", timeout=5000)
            went = page.evaluate("window.went")
            tops = [top for top, _ in went["frames"]]
            assert went["moved"], f"shut by {shut}, the sheet was taken away with nothing moving"
            painted = {name: sorted(set(keys) - COMPOSITED) for name, keys in went["moved"]
                       if set(keys) - COMPOSITED}
            assert painted == {}, f"shut by {shut}, painted on every frame: {painted}"
            assert tops == sorted(tops) and tops[-1] > tops[0], f"shut by {shut}, it did not go down: {tops}"
            assert {tall for _, tall in went["frames"]} == {round(height)}, f"shut by {shut}, it grew: {went}"
        browser.close()


# What goes down as something shuts, from when it starts until it has gone: what moves it, its top and its
# height on each frame, and whether a tap at (x, y) reaches the page under it. In `window.went`.
GOING = """([x, y]) => { window.went = null; new MutationObserver((_, watch) => {
  const going = document.querySelector("dialog.shutting");
  if (!going) return;
  watch.disconnect();
  const moved = document.getAnimations().filter((a) => a.effect.target === going)
    .map((a) => [a.animationName, [...new Set(a.effect.getKeyframes().flatMap(Object.keys))]]);
  const under = !document.elementFromPoint(x, y)?.closest("dialog");
  const frames = [];
  const frame = () => {
    if (!going.isConnected) return void (window.went = {moved, under, frames});
    const box = going.getBoundingClientRect();
    frames.push([Math.round(box.top), Math.round(box.height)]);
    requestAnimationFrame(frame);
  };
  frame();
}).observe(document.body, {childList: true, subtree: true, attributeFilter: ["class"]}); }"""


def test_the_discord_is_under_the_landing_pages_question_and_at_its_foot_and_in_help_and_more(site, capsys):
    """Owner, 2026-11-18: "we need to add socials to the site in general, on the landing page where its
    appropriate like at the bottom, and somewhere in the app as well, so users can join and share their
    thoughts as well as their requests to the devs". The owner's Discord: under the landing page's question
    and in its foot, and in the app in the account's sheet and on the Help page, for every plan, Free too.
    Each opens in a tab of its own. The site's Facebook, TikTok and Instagram are in the foot and nowhere else
    (owner, 2026-11-23: "they don't need to be mentioned anywhere else")."""
    from libs.settings import SOCIALS

    base, email, _ = site
    discord = SOCIALS["discord"]
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}, has_touch=True,
                                   is_mobile=True).new_page()
        page.goto(f"{base}/")
        foot = page.get_by_role("contentinfo")
        for link, href in ((page.locator("#ask").get_by_role("link", name="Join our Discord"), discord),
                           *((foot.get_by_role("link", name=name, exact=True), SOCIALS[name.lower()])
                             for name in ("Discord", "Facebook", "TikTok", "Instagram"))):
            expect(link).to_have_attribute("href", href)
            expect(link).to_have_attribute("target", "_blank")
        expect(page.locator("#ask .tile.community")).to_have_count(1)
        elsewhere = "a[href*='facebook'], a[href*='tiktok'], a[href*='instagram']"
        expect(page.locator("main").locator(elsewhere)).to_have_count(0)
        for width in (320, 390):
            page.set_viewport_size({"width": width, "height": 844})
            assert page.evaluate(FAULTS) == NO_FAULTS, f"the landing page at {width}px"

        _sign_up(page, base, email, capsys, member=False)
        _onboard(page)
        # Discord in the account's sheet on every page; where linking is not set up, joining alone behind it.
        page.get_by_role("button", name="Account", exact=True).click()
        page.get_by_role("dialog", name="Account").get_by_role("button", name="Discord").click()
        sheet = page.get_by_role("dialog", name="Join us on Discord")
        expect(sheet.get_by_role("link", name="Join our Discord")).to_have_attribute("href", discord)
        page.keyboard.press("Escape")
        page.get_by_role("button", name="Account", exact=True).click()
        page.get_by_role("dialog", name="Account").get_by_role("link", name="Help and support").click()
        expect(page.get_by_role("heading", name="Help and support", level=1)).to_be_visible()
        join = page.locator("main").get_by_role("link", name="Join our Discord")
        expect(join).to_have_attribute("href", discord)
        expect(page.locator(elsewhere)).to_have_count(0)
        browser.close()


def test_a_person_links_their_discord_from_the_menu_and_then_joins(site, capsys, monkeypatch):
    """Owner, 2026-11-19: "a solid way to make sure people do not miss the fact that there is a discord on the
    app ... link their discord first through the app, and then they can join the group after, so we can assign
    proper roles for them". Discord is a row of the menu on every page: in the account's sheet on a phone
    (owner, 2026-12-03, out of the bar up top), fitting the smallest; behind it, step one links on Discord's
    own page (here a stand-in that says yes), and they are back in Settings, told it worked, with joining the
    next step."""
    import httpx

    from services.api import discord_routes

    monkeypatch.setenv("DISCORD_CLIENT_ID", "discord-client-1")
    monkeypatch.setenv("DISCORD_CLIENT_SECRET", "discord-secret-1")

    def discord_api(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth2/token"):
            return httpx.Response(200, json={"access_token": "token-1", "token_type": "Bearer"})
        return httpx.Response(200, json={"id": "111111111111111111", "username": "jordan_e",
                                         "global_name": "Jordan E"})

    monkeypatch.setattr(discord_routes, "_client",
                        lambda: httpx.Client(transport=httpx.MockTransport(discord_api)))
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}, has_touch=True,
                                   is_mobile=True).new_page()
        _sign_up(page, base, email, capsys, member=False)
        _onboard(page)
        more = page.get_by_role("dialog", name="Account")
        for width in (320, 360, 390):
            page.set_viewport_size({"width": width, "height": 844})
            page.get_by_role("button", name="Account", exact=True).click()
            expect(more.get_by_role("button", name="Discord")).to_be_visible()
            assert page.evaluate(FAULTS) == NO_FAULTS, f"the account's sheet with Discord at {width}px"
            page.keyboard.press("Escape")

        # Discord's page, saying yes: straight back to the address it was given, with a code and the state.
        def says_yes(route) -> None:
            asked = parse_qs(urlsplit(route.request.url).query)
            assert asked["scope"] == ["identify"]
            route.fulfill(status=302, headers={"location": asked["redirect_uri"][0]
                                               + f"?code=code-1&state={asked['state'][0]}"})

        page.route("https://discord.com/oauth2/authorize**", says_yes)
        page.get_by_role("button", name="Account", exact=True).click()
        more.get_by_role("button", name="Discord").click()
        sheet = page.get_by_role("dialog", name="Join us on Discord")
        expect(sheet.get_by_role("link", name="Join our Discord")).to_be_visible()
        sheet.get_by_role("button", name="Link my Discord").click()

        expect(page.get_by_text("Your Discord is linked.")).to_be_visible()
        # Back on Help and support, whose Discord steps say it is linked, joining the one thing left to do.
        card = page.locator("section.contact.social")
        expect(card).to_contain_text("Linked as Jordan E")
        expect(card.get_by_role("link", name="Join our Discord")).to_have_class(re.compile(r"\bmain\b"))
        assert "discord=" not in page.url, "said once: a reload says nothing"
        browser.close()


def _every_source_is_under_the_hero(page) -> None:
    """Each source the harvest reads, once, by its name and with its logo drawn: the server's one list
    (`/stats`), so a source added or removed shows here without the page being touched."""
    from libs.corpus.boards import board_name
    from libs.settings import HARVEST_SOURCES

    strip = page.locator("#sources")
    names = [board_name(key) for key in HARVEST_SOURCES]
    expect(strip.locator(".drift-set:not([aria-hidden]) li")).to_have_text(names[::2] + names[1::2])
    strip.scroll_into_view_if_needed()
    # Every logo drawn, in the row and in its second time round.
    page.wait_for_function("""(all) => {
        const logos = [...document.querySelectorAll('#sources img')];
        return logos.length === all && logos.every((logo) => logo.naturalWidth);
    }""", arg=2 * len(HARVEST_SOURCES), timeout=5000)
    page.evaluate("scrollTo(0, 0)")


def test_the_landing_page_shows_every_source_and_a_phones_bar_is_four_places_and_their_account(site, capsys):
    """Under the hero, every source the harvest reads: the server's one list (`/stats`), which typed into
    the page said 25 sources long after that was true. Nothing runs off a phone's screen, and its bar keeps
    Sign in and Start free (owner, 2026-11-18). No sample review reaches a visitor. Sign in and sign up follow
    the address, going back included. And signed in, a phone's bar is an app's: four places and their account,
    the rest in its sheet (owner, 2026-11-17 and 2026-12-12)."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        page.goto(f"{base}/#/")
        _every_source_is_under_the_hero(page)
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        top = page.get_by_role("banner")
        expect(top.get_by_role("link", name="Start free")).to_be_visible()
        expect(top.get_by_role("link", name="Sign in")).to_be_visible()
        for width in (320, 360, 390):
            page.set_viewport_size({"width": width, "height": 844})
            assert page.evaluate(FAULTS) == NO_FAULTS, f"the bar at {width}px"
        # A review nobody wrote never reaches a visitor: the section waits for the first real one
        # (`web/src/landing/reviews.ts`).
        expect(page.locator("[data-sample]")).to_have_count(0)
        expect(page.locator(".reviews")).to_have_count(0)

        page.goto(f"{base}/#/signin")
        expect(page.get_by_role("heading", name="Sign in")).to_be_visible()
        page.goto(f"{base}/#/signup")
        expect(page.get_by_role("heading", name="Create your account")).to_be_visible()
        page.go_back()
        expect(page.get_by_role("heading", name="Sign in")).to_be_visible()

        _sign_up(page, base, email, capsys)
        _onboard(page)
        _a_phones_bar(page)
        browser.close()


def _a_phones_bar(page) -> None:
    """An app's (owner, 2026-11-17): four places (the map one since 2026-12-05) and their account, as a
    phone's own apps have (owner, 2026-12-12), the rest in the account's sheet, My documents first, then My
    search and Alerts (owner, 2026-12-11), and the account lit on one of them. Sign out is its last row, asked
    about before it signs out, so a stray tap changes nothing."""
    bar = page.locator(".menu .place:visible .place-short")
    expect(bar).to_have_text(["Jobs", "Saved", "Applied", "Map", "Account"], use_inner_text=True)
    page.get_by_role("button", name="Account", exact=True).click()
    more = page.get_by_role("dialog", name="Account")
    expect(more.locator(".more-row .place-name")).to_have_text(
        ["My documents", "My search", "Notifications", "Settings", "Help and support", "Discord", "Sign out"])
    more.get_by_role("link", name="My search").click()
    expect(page.get_by_role("heading", name="My search", level=1)).to_be_visible()
    expect(more).to_have_count(0)
    expect(page.get_by_role("button", name="Account", exact=True)).to_have_class(re.compile(r"\bon\b"))

    asked = page.get_by_role("dialog", name="Sign out?")
    page.get_by_role("button", name="Account", exact=True).click()
    more.get_by_role("button", name="Sign out").click()
    asked.get_by_role("button", name="Stay signed in").click()
    expect(asked).to_have_count(0)
    expect(page.get_by_role("heading", name="My search", level=1)).to_be_visible()
    page.get_by_role("button", name="Account", exact=True).click()
    more.get_by_role("button", name="Sign out").click()
    asked.get_by_role("button", name="Sign out").click()
    expect(page.locator(".landing")).to_be_visible()


def test_a_visitor_asks_a_person_a_question_from_the_foot_of_the_landing_page(site, capsys):
    """Signed out, a question goes where the Help sheet's form sends one: kept, and in the support inbox with
    the address to reply to (owner, 2026-11-17 night: "to the same place where we have inside the app"). The
    way there is the footer's last link, where the owner's own site was linked."""
    from libs.db import database

    base, email, _ = site
    asker = email.replace("jordan.", "sam.")
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        page.goto(f"{base}/#/")
        page.locator(".foot-row").get_by_role("link", name="Contact").click()
        ask = page.locator("#ask")
        expect(ask).to_be_in_viewport()
        send = ask.get_by_role("button", name="Send my question")
        expect(send).to_be_disabled()
        ask.get_by_label("Your email").fill(asker)
        ask.get_by_label("Your question").fill("Do I need a paid AI account to make a CV?")
        send.click()
        expect(ask).to_contain_text(asker)
        browser.close()
    assert "Do I need a paid AI account" in capsys.readouterr().out, "the support inbox has it"
    assert database()["contact_messages"].find_one({"email": asker})["user_id"] is None


def test_the_legal_pages_are_plain_text_from_the_foot_and_say_who_runs_the_site(site):
    """Terms, Privacy, Cookies and Data use, each a page of its own from the landing page's foot, saying who
    runs the site (`documents.OPERATOR`). Plain documents (owner, 2026-11-18: "just really simple text on the
    page"): no link to the other legal pages, no contents, no buttons, only the way back; and nothing off a
    phone's screen, tables included."""
    from libs.legal.documents import OPERATOR

    base, _email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        for width, height in ((390, 844), (1280, 900)):
            page = browser.new_context(**STILL, viewport={"width": width, "height": height}).new_page()
            for link, title, shown in (("Terms", "Terms of Service", f"Name: {OPERATOR['name']}"),
                                       ("Privacy", "Privacy Policy", "Cloudflare"),
                                       ("Cookies", "Cookie Policy", "install-later"),
                                       ("Data use", "Data Use Policy", "Your data is yours")):
                page.goto(f"{base}/#/")
                page.locator(".foot-row").get_by_role("link", name=link).click()
                doc = page.locator("main.legal")
                expect(doc.get_by_role("heading", level=1)).to_have_text(title)
                expect(doc).to_contain_text(shown)
                expect(doc.locator('a[href="/"]')).to_have_count(1)
                expect(page.get_by_role("button")).to_have_count(0)
                expect(page.locator("nav")).to_have_count(0)
                assert page.evaluate(FAULTS) == NO_FAULTS, f"{title} at {width}px"
            page.goto(f"{base}/#/terms")
            expect(page.locator("main.legal")).to_contain_text(f"Address: {OPERATOR['address']}")
            page.locator("main.legal").get_by_role("link", name="Back").click()
            expect(page.locator(".foot-row")).to_be_attached()
        browser.close()


def test_a_crawler_reads_each_public_page_as_a_visitor_sees_it(site, db, monkeypatch):
    """bingbot, the AI crawlers and link previews run none of the site's code, and every page was the word
    "Mahoraga" to them (SEO audit, 2026-11-25). The docgen worker's browser draws each public page as a
    visitor sees it, one a pass; a crawler is given that, and a browser the file its code draws, as before."""
    import httpx

    from libs import pages
    from libs.corpus.boards import board_name
    from libs.settings import HARVEST_SOURCES
    from services.docgen import pages as drawing

    base, _email, _ = site
    monkeypatch.setattr(drawing, "INSIDE", base)
    assert sorted(drawing.draw_due(db) for _ in pages.PUBLIC) == sorted(pages.PUBLIC), "each page once"
    assert drawing.draw_due(db) is None, "nothing is drawn again while every copy is of this deploy and new"

    def words(path: str, **headers: str) -> str:
        answer = httpx.get(f"{base}{path}", headers={"accept": "*/*", **headers})
        body = re.search(r"<body[^>]*>(.*)</body>", answer.text, re.S).group(1)
        return " ".join(re.sub(r"<[^>]+>", " ", body).split())

    home, terms = words("/"), words("/terms")
    assert len(home.split()) > 500, "the landing page's text, not an empty shell"
    assert board_name(HARVEST_SOURCES[0]) in home, "drawn once its data had come, the sources strip with it"
    assert "Terms of Service" in terms and len(terms.split()) > 1000, "the terms themselves"
    assert words("/terms", **{"sec-fetch-dest": "document"}) == "", "a browser: the file its code draws"

    # Each section of the landing page at its own address in each language (owner, 2026-12-23): that section
    # alone (and Get started), in the language its address names, its title the page's one heading, and the
    # bar's links to the others pages a search engine is told of.
    for path, (_section, language) in pages.SECTION_PAGES.items():
        drawn = httpx.get(f"{base}{path}", headers={"accept": "*/*"}).text
        shown = re.findall(r'<section id="([^"]+)" class="section', drawn)
        assert len(set(shown) - {"start"}) == 1 and drawn.count("<h1") == 1, (path, shown)
        assert re.search(rf'<html[^>]* lang="{language}"', drawn), f"{path}: in its language"
        assert 'class="hero"' not in drawn, f"{path}: its section alone, not the landing page"
        dock = re.search(r'<nav class="dock".*?</nav>', drawn, re.S).group(0)
        linked = {href for href in re.findall(r'href="(/[^"#]*)"', dock) if href != "/"}
        assert len(linked) >= 3 and linked <= set(pages.PUBLIC), (path, linked)


def _says_more(line, *, tap: bool = False) -> None:
    """A card's line says more when its question mark is pointed at, or tapped on a phone, which has nothing
    to point with: unseen until then."""
    said = line.locator(".explain-text")
    expect(said).to_be_hidden()
    (line.locator(".explain-mark").click if tap else line.locator(".explain-mark").hover)()
    expect(said).to_be_visible()
    expect(said).not_to_be_empty()


def _one_line_each(page) -> None:
    """Every line of every pricing card on one line, its question mark beside it (owner, 2026-11-16: "so it
    doesn't bump on the lines"): its words in one box, and they and the mark no taller than one line. A
    bonus's tag has a row of its own above them."""
    page.evaluate("document.fonts.ready.then(() => true)")
    broken = page.evaluate("""() => [...document.querySelectorAll('.price-list li .line')].filter((words) => {
        const tall = parseFloat(getComputedStyle(words.closest('li')).lineHeight) * 1.5;
        return words.getClientRects().length > 1 || words.parentElement.getBoundingClientRect().height > tall;
    }).map((words) => words.textContent)""")
    assert broken == [], f"on two lines at {page.viewport_size['width']}px: {broken}"


def _an_admin_picks_a_bonus(page) -> None:
    """Admin's editor: what each card gives apart as a bonus, from what its plan has, two at most (owner,
    2026-11-17), the preview following before anything is saved. The words are the site's in each language it
    is read in (owner, 2026-12-05), never typed here."""
    expect(page.get_by_role("heading", name="Who is on which plan")).to_be_visible()
    editor = page.locator(".pricing-admin")
    editor.get_by_role("group", name="Card").get_by_role("button", name="Member", exact=True).click()
    bonus = editor.get_by_role("group", name="Given as a bonus on this card")
    expect(bonus.get_by_role("switch", name="ATS check")).to_be_checked()
    bonus.get_by_role("switch", name="Add a job").check()
    expect(bonus.get_by_role("switch", name="CVs")).to_be_disabled()
    expect(editor.locator(".price-card").last.locator(".price-list li.bonus")).to_have_count(2)
    editor.get_by_role("button", name="Save the cards").click()
    expect(editor.get_by_role("status")).to_have_text("Saved. The landing page shows it now.")


def test_the_landing_page_offers_free_and_member_and_an_admin_picks_the_bonus(site, capsys):
    """Two cards while Starter has no price: Free, a line for each thing every account has and nothing it
    lacks (owner, 2026-12-23); and Member, its bonus apart in a box that says it is one, its free days on a
    tab, which signs up for the membership. Each line on one line; the CV's and the cover letter's with a
    question mark that says more when pointed at or tapped, what they are made with, and no other (owner,
    2026-12-23: "keep the question marks on the ones like cv or cover just for the disclaimer"). The price is
    Stripe's: none here, where Stripe is not set up, rather than a wrong one. An admin picks a card's bonus,
    watching it as a visitor will see it, and the landing page says it, on the smallest phone too (owner,
    2026-11-12 to 2026-11-17)."""
    from libs.db import database

    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 1280, "height": 900}).new_page()
        page.goto(f"{base}/#/")
        cards = page.locator(".price-card")
        expect(cards).to_have_count(2)
        expect(cards.first.locator(".price-list li")).to_have_count(4)
        expect(cards.last.locator(".price-badge")).to_be_visible()
        # The bonus in a box of its own that says it is one (owner, 2026-11-17: "show that properly").
        expect(cards.last.locator(".price-list li.bonus .bonus-tag")).to_have_count(1)
        explained = cards.last.locator(".price-list li").filter(has=page.locator(".explain-mark"))
        expect(explained).to_have_count(2)
        expect(cards.first.locator(".explain-mark")).to_have_count(0)
        _says_more(explained.first)
        expect(page.locator(".price-amount")).to_have_count(0)
        _one_line_each(page)
        expect(cards.first.get_by_role("link")).to_have_attribute("href", "/signup")
        expect(cards.last.get_by_role("link")).to_have_attribute("href", "/signup?plan=member")

        _sign_up(page, base, email, capsys)
        _onboard(page)
        database().users.update_one({"email": email}, {"$set": {"is_admin": True}})
        page.goto(f"{base}/#/admin/subscriptions")
        _an_admin_picks_a_bonus(page)

        visitor = browser.new_context(**STILL, viewport={"width": 320, "height": 640}).new_page()
        visitor.goto(f"{base}/#/")
        expect(visitor.locator(".price-card").last.locator(".price-list li.bonus")).to_have_count(2)
        tapped = visitor.locator(".price-card").last.locator(".price-list li").filter(
            has=visitor.locator(".explain-mark")).first
        _says_more(tapped, tap=True)
        box = tapped.locator(".explain-text").bounding_box()
        assert box and box["x"] >= 0 and box["x"] + box["width"] <= 320, f"past a small phone's edge: {box}"
        assert visitor.evaluate("document.documentElement.scrollWidth") <= 320, "past a small phone's edge"
        _one_line_each(visitor)
        browser.close()


# What a screen of the site gets wrong at one size: anything past the screen's edge that nothing clips or
# scrolls; anything in a top bar, the landing page's sections or the menu sitting on something else there (a
# phone's menu is fixed to the foot of the screen, a layer of its own, and is left out); a button, a box or a
# tag past the card it sits in; a word broken across two lines. The last two are what Hungarian's longer words
# did that the first two could not see: "Módosítás" past its card and "Jelentkeztem" in two at 320px
# (2026-12-07).
FAULTS = r"""() => {
  const named = (el) => `${el.tagName.toLowerCase()} "${(el.textContent || "").trim().slice(0, 30)}"`;
  const clips = (el) => /(hidden|clip|auto|scroll)/.test(getComputedStyle(el).overflowX);
  const clipped = (el) => {
    for (let up = el.parentElement; up && up !== document.body; up = up.parentElement) {
      if (clips(up)) return true;
    }
    return false;
  };
  const shown = (el) => !el.closest("svg, [aria-hidden=true]") && el.getClientRects().length;
  const off = [...document.querySelectorAll("body *")]
    .filter(shown)
    .filter((el) => {
      const box = el.getBoundingClientRect();
      return (box.right > innerWidth + 1 || box.left < -1) && !clipped(el);
    })
    .map(named);
  const fixed = (el) => getComputedStyle(el.closest(".menu") ?? el).position === "fixed";
  const inBar = [...document.querySelectorAll(":is(.topbar, .menu, .lp-top, .dock) :is(a, button, select)")]
    .filter((el) => el.getClientRects().length && !fixed(el));
  const across = (p, q) => Math.min(p.right, q.right) - Math.max(p.left, q.left);
  const down = (p, q) => Math.min(p.bottom, q.bottom) - Math.max(p.top, q.top);
  const over = [];
  inBar.forEach((a, i) => inBar.slice(i + 1).forEach((b) => {
    if (a.contains(b) || b.contains(a)) return;
    const p = a.getBoundingClientRect(), q = b.getBoundingClientRect();
    if (across(p, q) > 1 && down(p, q) > 1) over.push(`${named(a)} over ${named(b)}`);
  }));
  // The card a control sits in: the nearest box with an edge or a ground of its own, unless something on the
  // way clips or scrolls it.
  const card = (el) => {
    for (let up = el.parentElement; up && up !== document.body; up = up.parentElement) {
      const style = getComputedStyle(up);
      if (parseFloat(style.borderRightWidth) || style.backgroundColor !== "rgba(0, 0, 0, 0)") return up;
      if (clips(up)) return null;
    }
    return null;
  };
  const spill = [...document.querySelectorAll("button, .button, input, select, textarea, .tag, .word")]
    .filter(shown)
    .filter((el) => {
      const box = el.getBoundingClientRect(), up = card(el);
      if (!up || box.width < 2 || box.height < 2) return false;
      const edge = up.getBoundingClientRect();
      return box.right > edge.right + 1 || box.left < edge.left - 1;
    })
    .map(named);
  const split = [];
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node; (node = walk.nextNode());) {
    const el = node.parentElement;
    if (!el || !shown(el) || el.closest("textarea, select")) continue;
    const whole = document.createRange();
    whole.selectNodeContents(node);
    if (new Set([...whole.getClientRects()].map((r) => Math.round(r.top))).size < 2) continue;
    for (const word of node.textContent.matchAll(/[\p{L}\p{N}]{4,}/gu)) {
      const range = document.createRange();
      range.setStart(node, word.index);
      range.setEnd(node, word.index + word[0].length);
      const lines = [...range.getClientRects()].filter((r) => r.width > 1);
      if (lines.length > 1 && Math.abs(lines[0].top - lines[lines.length - 1].top) > 4) {
        split.push(`${named(el)}: ${word[0]}`);
      }
    }
  }
  return {off, over, spill, split};
}"""
NO_FAULTS = {"off": [], "over": [], "spill": [], "split": []}


# A pricing card past the screen's edge. The landing page clips sideways, so FAULTS passes it: the Hungarian
# cards ran 38px off a 320px phone, held open by a button and a crossed-out price that could not wrap
# (2026-12-06).
CARDS_OFF = """() => [...document.querySelectorAll('.price-card')].filter((card) => {
  const box = card.getBoundingClientRect();
  return box.left < -1 || box.right > innerWidth + 1;
}).map((card) => card.querySelector('h3').textContent)"""

# A title wider than its own box, which the landing page clips too: three Hungarian titles, each phrase of
# them kept on one line, ran up to 50px off a 320px and a 360px phone (2026-12-09).
TITLES_OFF = """() => [...document.querySelectorAll('.landing :is(h1, h2, h3)')]
  .filter((title) => title.scrollWidth > title.clientWidth + 1).map((title) => title.textContent)"""


# How far the bar's sections stand from the middle of a laptop's screen: 82px to the left at every width, the
# room shared out between two sides of unlike width (owner, 2026-12-25: "the header is misaligned").
BAR_OFF = """() => {
  const {left, right} = document.querySelector('.dock').getBoundingClientRect();
  return Math.abs((left + right) / 2 - document.documentElement.clientWidth / 2);
}"""


def test_nothing_runs_off_the_screen_or_over_something_else_at_any_size(site, capsys):
    """A phone, a tablet and a laptop: on the landing page and the Jobs page, nothing past the screen's
    edge, and nothing in the top bar on top of anything else in it. A tablet held upright had the laptop's
    bar of words, which ran under its own buttons at 768px and 820px (2026-11-06). The Hungarian landing page
    too, whose longer words ran the bar off a phone and the price lines onto two (2026-12-05), and whose
    sections, centred on the screen, ran under the bar's buttons from 1024px to 1280px (2026-12-07). And the
    app in Hungarian: a card asking whether they applied, its answer's word in two at 320px, and a look's
    Change past its card (2026-12-07). And the landing page's titles, a phrase of which was kept on one line
    however narrow the phone (2026-12-09)."""
    base, email, _ = site
    sizes = (320, 360, 390, 768, 820, 1024, 1280, 1440)
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        # In a browser of its own: the language it is read in is kept.
        hungarian = browser.new_context(**STILL, viewport={"width": 1280, "height": 900}).new_page()
        hungarian.goto(f"{base}/hu")
        expect(hungarian.locator("h1")).to_be_visible()
        for width in sizes:
            hungarian.set_viewport_size({"width": width, "height": 900})
            assert hungarian.evaluate(FAULTS) == NO_FAULTS, f"Hungarian landing at {width}px"
            assert hungarian.evaluate(CARDS_OFF) == [], f"Hungarian landing at {width}px"
            assert hungarian.evaluate(TITLES_OFF) == [], f"Hungarian landing at {width}px"
            assert width < 1280 or hungarian.evaluate(BAR_OFF) < 2, f"Hungarian sections at {width}px"
            _one_line_each(hungarian)

        page = browser.new_context(**STILL, viewport={"width": 1280, "height": 900}).new_page()
        page.goto(f"{base}/#/")
        expect(page.locator("h1")).to_be_visible()
        for width in sizes:
            page.set_viewport_size({"width": width, "height": 900})
            assert page.evaluate(FAULTS) == NO_FAULTS, f"landing at {width}px"
            assert page.evaluate(CARDS_OFF) == [], f"landing at {width}px"
            assert page.evaluate(TITLES_OFF) == [], f"landing at {width}px"
            assert width < 1280 or page.evaluate(BAR_OFF) < 2, f"the sections in the bar at {width}px"

        _sign_up(page, base, email, capsys, member=False)
        page.goto(f"{base}/#/upgrade")
        expect(page.get_by_role("heading", name="Become a member")).to_be_visible()
        for width in sizes:
            page.set_viewport_size({"width": width, "height": 900})
            assert page.evaluate(FAULTS) == NO_FAULTS, f"the membership's page at {width}px"
        _member(page, email)
        page.goto(f"{base}/#/")
        _onboard(page)
        expect(page.get_by_role("heading", name="2 jobs match your keywords")).to_be_visible()
        for width in sizes:
            page.set_viewport_size({"width": width, "height": 900})
            assert page.evaluate(FAULTS) == NO_FAULTS, f"jobs at {width}px"

        page.evaluate("localStorage.setItem('language', 'hu')")
        page.goto(f"{base}/jobs")
        with page.context.expect_page() as posting:
            page.locator("article.job-card .apply").first.click()
        posting.value.close()
        expect(page.locator("article.job-card .replies")).to_be_visible()
        for width in sizes:
            page.set_viewport_size({"width": width, "height": 900})
            assert page.evaluate(FAULTS) == NO_FAULTS, f"Hungarian jobs, a posting opened, at {width}px"
        page.goto(f"{base}/documents")
        expect(page.locator(".look").first).to_be_visible()
        for width in sizes:
            page.set_viewport_size({"width": width, "height": 900})
            assert page.evaluate(FAULTS) == NO_FAULTS, f"Hungarian documents at {width}px"
        browser.close()


def test_setting_up_is_two_screens_and_the_second_reads_the_search_off_the_cv(site, capsys):
    """Setting up is two screens (2026-12-04; there were four): the CV alone, then "Is this right?", the
    search read off it to check: two of their own words already filtering, a "+ Add" that always answers,
    countries and languages picked by typing, ways of working as switches. Its one button keeps all of it and
    opens their jobs. No cover letter, About you or "You're all set" is asked for on the way: each is asked
    where it is used."""
    from libs.db import database
    from libs.db.models import User, UserConfig

    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        expect(page.locator("label.drop")).to_have_count(1)
        _upload(page)

        # Said to be setting up their profile, with the steps left before their jobs.
        steps = page.get_by_role("list", name="Set up your profile")
        expect(steps.get_by_role("listitem")).to_have_count(2)
        expect(steps.locator("[aria-current=step]")).to_have_count(1)
        # Two of their own job titles are filters already, so the list reads as one they can add to.
        for word in ("backend engineer", "software engineer"):
            expect(page.locator(".word.green", has_text=word)).to_be_visible()

        # Two words is one short of a search, and the page says so where the button is.
        expect(page.get_by_role("button", name="Show me my jobs")).to_be_disabled()
        expect(page.locator("form .unsaved")).to_be_visible()

        # "+ Add" is never greyed out: empty, it puts the cursor in the box; with a word, it adds it.
        box = page.get_by_label(f"Add to: {WANT}")
        add = box.locator("..").get_by_role("button", name="+ Add")
        expect(add).to_be_enabled()
        add.click()
        expect(box).to_be_focused()
        box.fill("golang")
        add.click()
        expect(page.locator(".word.green", has_text="golang")).to_be_visible()

        # A long phrase is said to be one.
        expect(page.get_by_text("Long phrases find fewer jobs")).to_have_count(0)
        box.fill("team coordinator and co lead")
        box.press("Enter")
        expect(page.get_by_text("Long phrases find fewer jobs")).to_contain_text(
            "“team coordinator and co lead”")

        _countries_and_languages_by_typing(page)

        # Remote and hybrid are on to begin with; one more switch, and on-site jobs are theirs too.
        expect(page.get_by_role("switch", name=re.compile("^Hybrid"))).to_be_checked()
        page.get_by_role("switch", name=re.compile("^On-site")).click()
        assert page.evaluate(FAULTS) == NO_FAULTS, "the second screen at 390px"

        page.get_by_role("button", name="Show me my jobs").click()
        expect(page.locator(".menu")).to_be_visible()
        browser.close()

    db = database()
    user = db[User.COLLECTION].find_one({"email": email})
    assert user["onboarding_completed_at"] is not None
    section = db[UserConfig.COLLECTION].find_one({"user_id": user["_id"]})["config"]["sections"][0]
    assert {"backend engineer", "software engineer", "golang"} <= set(section["keywords"])
    assert section["locations"] == ["france"], "what the chips said is what was saved"
    assert section["workplaces"] == ["remote", "hybrid", "onsite"]
    assert db[UserConfig.COLLECTION].find_one({"user_id": user["_id"]})["config"]["languages"] == ["en"]


def _countries_and_languages_by_typing(page) -> None:
    """Read off the CV: Berlin, as its country. Another is typed; the first taken off. A search needs a
    language: the last one taken off, the page says so and the button waits for one."""
    expect(page.locator(".word.plain", has_text="Germany")).to_be_visible()
    page.get_by_label("Add to: Countries").fill("France")
    page.get_by_label("Add to: Countries").press("Enter")
    page.get_by_role("button", name="Remove Germany").click()
    expect(page.locator(".word.plain", has_text="France")).to_be_visible()
    expect(page.locator(".word.plain", has_text="Germany")).to_have_count(0)
    # A search needs a language: the last one taken off, the page says so and the button waits.
    page.get_by_role("button", name="Remove English").click()
    page.get_by_role("button", name="Remove German", exact=True).click()
    expect(page.get_by_text("pick a language")).to_be_visible()
    expect(page.get_by_role("button", name="Show me my jobs")).to_be_disabled()
    page.get_by_label("Add to: Languages").fill("English")
    page.get_by_label("Add to: Languages").press("Enter")


def _readable_under_the_pointer(button) -> None:
    """A pressed button's label is the page's background colour on the ink: the hover painted it in ink as
    well, and the label vanished (2026-11-04)."""
    button.hover()
    ink, ground = button.evaluate("b => [getComputedStyle(b).color, getComputedStyle(b).backgroundColor]")
    assert ink != ground, f"the label is {ink} on {ground}"


def test_about_you_is_asked_for_until_it_says_enough(site, capsys):
    """Owner, 2026-11-22: About you empty, or 150 words or fewer, and the site keeps asking, saying why: a
    red dot on My documents, a note pinned at the top of the bell that takes them to the box, ready to type
    in, and one over the box. The box counts the words as they are typed, and keeps itself (2026-12-04): left,
    it is saved, and past 150 the asking goes. The note over the box stays, with what the text is used for and
    a suggestion for getting more into it (owner, 2026-12-10): a question to copy into an AI they already use
    (owner, 2026-12-21)."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        context = browser.new_context(**STILL, viewport={"width": 1280, "height": 900})
        context.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
        page = context.new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        dot = page.locator(".menu .place", has_text="My documents").locator(".place-dot")
        expect(dot).to_be_visible()

        # The bell's note: unread, with no × to put it away, and a link to the box.
        page.locator(".bell-wrap > button.bell").click()
        note = page.get_by_role("dialog", name="Updates").locator(".bell-row.pinned")
        expect(note).to_contain_text("Tell us about yourself")
        expect(note).to_contain_text("We use it to score every job for you, find more jobs that fit you and")
        expect(note.locator(".bell-x")).to_have_count(0)
        note.get_by_role("link", name=re.compile("Write it now")).click()
        box = page.get_by_role("textbox", name="About you")
        expect(box).to_be_focused()
        expect(page.locator(".about-nudge.asking")).to_contain_text("Tell us about yourself")
        copy = page.locator(".about-nudge .about-help button")
        said = copy.inner_text()
        copy.click()
        expect(copy).not_to_have_text(said)
        assert len(page.evaluate("navigator.clipboard.readText()").splitlines()) > 3, "the question, copied"

        meter = page.locator(".word-meter")
        box.fill("I run night shifts in a warehouse. " * 10)
        expect(meter).to_have_text("70 words. Write more than 150.")
        box.blur()
        expect(page.locator(".about-nudge")).to_contain_text("You have written 70 words.")
        expect(dot).to_be_visible()

        box.fill("I run night shifts in a warehouse. " * 25)
        expect(meter).to_contain_text("175 words. That is enough to work with.")
        box.blur()
        expect(page.locator(".about-nudge.asking")).to_have_count(0)
        expect(page.locator(".about-nudge .about-help")).to_be_visible()
        expect(dot).to_have_count(0)
        page.locator(".bell-wrap > button.bell").click()
        expect(page.get_by_role("dialog", name="Updates").locator(".bell-row.pinned")).to_have_count(0)
        browser.close()


def test_the_admin_charts_the_jobs_found_in_each_country(site, capsys):
    """Where the jobs come from through time, all countries and each, and how many LinkedIn jobs still
    wait for their text (owner, 2026-11-04). Lines on a time axis, a hue a country: the busiest five
    drawn, any other ticked in, and a country keeps its hue when another is taken away (2026-11-05). The
    countries fold under one button and open over the chart, not above it (2026-11-06)."""
    from libs.db import database

    busiest, an_hour_ago = _counted_by_country(database())
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = _admin_chart(browser, site, capsys)

        expect(page.locator(".facts", has_text="LinkedIn").locator("strong")).to_have_text("8")
        chart = page.get_by_role("img", name="Jobs found: new jobs per hour")
        expect(chart).to_be_visible()
        legend = page.get_by_role("list", name="Lines drawn").get_by_role("listitem")
        expect(legend).to_have_text(["All countries", *busiest[:5]])

        table = page.locator(".country-table").first  # the countries; the sources are the second
        expect(table).to_be_hidden()
        where = chart.bounding_box()["y"]
        page.locator("summary", has_text="6 drawn").click()
        expect(table.locator("tbody label")).to_have_text(["All countries", *busiest, "Not known"])
        assert chart.bounding_box()["y"] == where, "opened over the chart, which stays where it was"
        france = table.locator("label", has_text="France").locator(".line-key")
        hue = france.evaluate("key => getComputedStyle(key).backgroundColor")
        page.get_by_role("checkbox", name="Germany").uncheck()
        expect(legend).to_have_text(["All countries", *[name for name in busiest[:5] if name != "Germany"]])
        assert france.evaluate("key => getComputedStyle(key).backgroundColor") == hue, "France kept its hue"
        page.get_by_role("checkbox", name="Italy").check()
        expect(legend).to_contain_text(["Italy"])
        # All countries together is a line like the others: off, and on again.
        page.get_by_role("checkbox", name="All countries").uncheck()
        expect(legend.first).not_to_have_text("All countries")
        page.get_by_role("checkbox", name="All countries").check()
        # Shut by a tap anywhere else.
        page.get_by_role("heading", name="Jobs found by country").click()
        expect(table).to_be_hidden()

        # Read without a pointer: the arrow keys walk the hours, every series' number at each.
        page.get_by_label("Jobs found, new jobs per hour: arrow keys read each in turn").focus()
        tip = page.locator(".trend-tip")
        expect(tip).to_contain_text("so far")
        expect(tip).to_contain_text("8All countries")
        page.keyboard.press("ArrowLeft")
        expect(tip).to_contain_text(f"{an_hour_ago:,}All countries")

        # A phone does not scroll sideways, the countries open included. Waited for: the chart is drawn at the
        # width it measures, measured again once the window changes, and read at once it was still the
        # desktop's 1,104 px one run in two.
        page.set_viewport_size({"width": 390, "height": 900})
        page.locator("summary", has_text="6 drawn").click()
        expect(table).to_be_visible()
        page.wait_for_function("document.documentElement.scrollWidth <= 390", timeout=5000)
        if shot := os.environ.get("E2E_SHOT"):
            page.set_viewport_size({"width": 1280, "height": 900})
            page.locator("h2", has_text="Jobs found by country").locator("..").screenshot(path=shot)
        browser.close()


def test_the_admin_chart_picks_how_far_back_and_what_one_point_is_apart_and_its_scale(site, capsys):
    """How far back it shows and what one point stands for are picked apart, everything counted included,
    and a step that would draw too many points over a range is not offered. A log scale shows a small
    country's changes beside a big one's (owner, 2026-11-06)."""
    from libs.db import database

    _counted_by_country(database())
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = _admin_chart(browser, site, capsys)
        show, point = page.get_by_label("Show", exact=True), page.get_by_label("One point is", exact=True)
        chart = page.get_by_role("img", name=re.compile("^Jobs found: new jobs per"))

        # The hours' counts are hundreds: an even axis steps by a hundred, a log one by ten times.
        ten = page.locator("text.trend-axis", has_text=re.compile(r"^10$"))
        expect(chart).to_have_accessible_name("Jobs found: new jobs per hour")
        expect(ten).to_have_count(0)
        page.get_by_role("button", name="Log", exact=True).click()
        expect(chart).to_have_accessible_name("Jobs found: new jobs per hour, on a log scale")
        expect(ten).to_have_count(1)
        page.get_by_role("button", name="Even", exact=True).click()

        point.select_option(label="15 minutes")
        expect(chart).to_have_accessible_name("Jobs found: new jobs per 15 minutes")
        expect(show).to_have_value("24")
        show.select_option(label="30 days")
        expect(chart).to_have_accessible_name("Jobs found: new jobs per day")
        expect(point.locator("option")).to_have_text(
            ["1 hour", "2 hours", "4 hours", "8 hours", "12 hours", "1 day"])
        # Everything counted: thirty hours, so a run a point again.
        show.select_option(label="All time")
        expect(chart).to_have_accessible_name("Jobs found: new jobs per 15 minutes")
        expect(page.get_by_text("Counting began")).to_have_count(0)
        browser.close()


def test_the_admin_chart_counts_every_job_board_at_first_and_only_those_ticked(site, capsys):
    """Every source counted when the page opens, each listed with its own jobs, the counts kept before
    sources were among them; one left out takes its jobs out of the lines. Its dropdown and the countries'
    are the size of the selects and buttons beside them (owner, 2026-11-10)."""
    from libs.db import database
    from libs.settings import HARVEST_SOURCES

    # Every source on the one list, and the jobs whose source was never recorded: 20 when it was typed here,
    # and wrong the day three sources were added (2026-11-22).
    boards = len(HARVEST_SOURCES) + 1
    _counted_by_country(database())
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = _admin_chart(browser, site, capsys)
        # Measured once all six are drawn: two come with the chart's own answer, after its heading, and
        # measuring at once failed one run in three (2026-11-11).
        expect(page.locator(".chart-controls :is(select, summary, button.toggle)")).to_have_count(6)
        heights = page.evaluate("""() => [...document.querySelectorAll(
            '.chart-controls :is(select, summary, button.toggle)')].map((box) => box.offsetHeight)""")
        assert len(heights) == 6 and len(set(heights)) == 1, f"one size for every box in the row: {heights}"

        total = page.locator(".trend-head strong")
        everything = int(total.text_content().replace(",", ""))
        page.locator("summary", has_text=f"All {boards}").click()
        sources = page.locator(".country-table").filter(has_text="Source")
        expect(sources.get_by_role("checkbox")).to_have_count(boards + 1)
        for box in sources.get_by_role("checkbox").all():
            expect(box).to_be_checked()
        expect(sources.locator("tr", has_text="LinkedIn")).to_contain_text("8")
        sources.get_by_role("checkbox", name="Not recorded").uncheck()
        expect(total).to_have_text("8")
        expect(page.locator("summary", has_text=f"{boards - 1} of {boards}")).to_be_visible()
        sources.get_by_role("checkbox", name="All sources").check()
        expect(total).to_have_text(f"{everything:,}")
        sources.get_by_role("checkbox", name="All sources").uncheck()
        expect(page.get_by_text("No source is ticked.")).to_be_visible()
        browser.close()


def test_admin_shows_every_sources_controls_at_the_values_the_harvest_reads(site, capsys):
    """Every source has its row in Admin → Settings, each control at the value a run reads. The choices for
    pages went to 20 and no further, so Platsbanken's and No Fluff Jobs' 10 were shown as something the
    harvest does not read (2026-11-23). No board is read a number of pages a run any more (2026-12-01). And
    the AI tab's dropdowns stand at the model and effort the docgen worker reads (2026-12-05)."""
    from libs.settings import DEFAULT_DOCUMENT_MODELS, DEFAULT_SOURCE_FRESHNESS_HOURS

    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = _admin_chart(browser, site, capsys)
        page.get_by_role("button", name="Settings").click()
        for name in ("arbeitnow", "remoteok", "platsbanken", "reed"):
            expect(page.get_by_label(f"{name} freshness")).to_have_value(
                str(DEFAULT_SOURCE_FRESHNESS_HOURS[name]))
        expect(page.get_by_label("reed pages per cycle")).to_have_count(0)
        page.get_by_role("button", name="AI", exact=True).click()
        letters = DEFAULT_DOCUMENT_MODELS["cover"]["anthropic"]
        expect(page.get_by_label("Claude, Cover letter")).to_have_value(letters)
        expect(page.get_by_label("ChatGPT thinks, CV")).to_have_value("")
        browser.close()


def test_no_page_of_the_site_asks_for_anything_its_own_policy_refuses(site, capsys):
    """The site tells every browser what a page of it may load and run (`services/api/guard.py`), and a
    browser refuses the rest without a word to anybody but its console: a script the page wrote into itself,
    a picture from somewhere not named. Every place is walked, signed out and in, a look's picture drawn and
    an admin's tabs opened, and no browser was given cause to refuse anything (2026-11-20)."""
    from libs.db import database

    base, email, _ = site
    refused: list[str] = []
    asking: set = set()

    def heard(message) -> None:
        if "Content Security Policy" in message.text or "Refused to" in message.text:
            refused.append(message.text)

    def asked(request) -> None:
        # Not the Pipeline tab's stream, which is held open for as long as the tab is.
        if not request.url.endswith("/admin/pipeline/stream"):
            asking.add(request)

    def answered(request) -> None:
        asking.discard(request)

    def left(frame) -> None:
        if frame.parent_frame is None:
            asking.clear()

    def drawn(page) -> None:
        """Until the page has asked for everything it is going to and has had it: nothing on its way, three
        looks running, a twentieth of a second apart. At most ten seconds, which fails here and not later."""
        quiet = 0
        for _ in range(200):
            page.wait_for_timeout(50)
            quiet = 0 if asking else quiet + 1
            if quiet == 3:
                return
        raise AssertionError(f"still waiting on {sorted(request.url for request in asking)}")

    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 1280, "height": 900}).new_page()
        page.on("console", heard)
        page.on("request", asked)
        page.on("requestfinished", answered)
        page.on("requestfailed", answered)
        # A page loaded again drops what the last one was waiting for, and nothing says so of each.
        page.on("framenavigated", left)
        page.goto(f"{base}/")
        expect(page.locator("html")).to_have_attribute("data-theme", "light")
        for place in ("signin", "privacy", "terms"):
            page.goto(f"{base}/#/{place}")
            drawn(page)
        _sign_up(page, base, email, capsys)
        _onboard(page)
        database().users.update_one({"email": email}, {"$set": {"is_admin": True}})
        page.reload()
        for place in ("", "applied", "words", "alerts", "documents", "settings", "upgrade", "add",
                      "bookmarks", "admin/health", "admin/settings", "admin/ai", "admin/corpus",
                      "admin/latency", "admin/accounts", "admin/subscriptions", "admin/outcomes",
                      "admin/messages", "admin/pipeline"):
            page.goto(f"{base}/#/{place}")
            drawn(page)
        expect(page.get_by_text("Found and stored")).to_be_visible()
        browser.close()

    assert refused == []


def test_admins_accounts_come_a_page_at_a_time_and_an_address_finds_one(site, capsys):
    """Every account was read and drawn on each open of Admin, whichever tab was asked for. The Accounts tab
    reads a page of them, says how many there are, and finds one by a piece of its address (2026-11-20)."""
    from datetime import timedelta

    from libs.db import database, insert, now
    from libs.db.models import User
    from services.api.admin_routes import USERS_PAGE

    base, email, _ = site
    for at in range(USERS_PAGE):  # joined after the admin, who is the first on the first page
        insert(database(), User(email=f"member{at:03}@example.org", password_hash="x", status="active",
                                email_verified_at=now(), created_at=now() + timedelta(days=1, seconds=at)))
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 1280, "height": 900}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        database().users.update_one({"email": email}, {"$set": {"is_admin": True}})
        page.goto(f"{base}/#/admin/accounts")
        rows = page.locator("tr.row-link")

        expect(page.locator("p.facts")).to_contain_text(f"{USERS_PAGE + 1}")
        expect(rows).to_have_count(USERS_PAGE)
        expect(rows.first).to_contain_text(email)

        page.get_by_role("button", name="Next").click()
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text(f"member{USERS_PAGE - 1:03}@example.org")

        page.get_by_role("searchbox", name="Find an account by its email address").fill("member007")
        expect(rows).to_have_count(1)
        expect(rows.first).to_contain_text("member007@example.org")
        browser.close()


def test_two_parts_of_a_page_that_read_one_address_ask_for_it_once(site, capsys):
    """The Subscriptions tab's figures and its pricing editor both draw the prices as visitors see them, and
    each asked the server for them, as a page and the read-ahead of the same address did. Whoever asks for a
    read already on its way gets its answer (`kept.ts`, 2026-11-20)."""
    from urllib.parse import urlparse

    from libs.db import database

    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 1280, "height": 900}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        database().users.update_one({"email": email}, {"$set": {"is_admin": True}})
        page.reload()
        expect(page.locator(".menu .place", has_text="Admin")).to_be_visible()
        asked: list[str] = []
        page.on("request", lambda request: asked.append(urlparse(request.url).path))

        page.goto(f"{base}/#/admin/subscriptions")
        expect(page.locator(".pricing-admin")).to_be_visible()

        assert asked.count("/pricing") == 1, asked
        browser.close()


def test_an_account_page_goes_back_to_all_accounts(site, capsys):
    """Its back link, and the browser's, land on Admin's Accounts, not on its first tab: each tab has its
    own address (owner, 2026-11-10)."""
    from libs.db import database

    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 1280, "height": 900}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        database().users.update_one({"email": email}, {"$set": {"is_admin": True}})
        page.reload()
        page.locator(".menu .place", has_text="Admin").click()
        page.get_by_role("button", name="Accounts").click()
        accounts = page.get_by_role("heading", name="Accounts")
        page.locator("tr.row-link", has_text=email).click()
        expect(page.get_by_role("link", name="← All accounts")).to_be_visible()

        page.get_by_role("link", name="← All accounts").click()
        expect(accounts).to_be_visible()
        expect(page.locator(".tab.on")).to_have_text("Accounts")
        page.locator("tr.row-link", has_text=email).click()
        expect(page.get_by_role("link", name="← All accounts")).to_be_visible()
        page.go_back()
        expect(accounts).to_be_visible()
        # A reload stays on the tab it was on.
        page.reload()
        expect(page.locator(".tab.on")).to_have_text("Accounts")
        browser.close()


def _admin_chart(browser, site, capsys):
    """A new account made an admin, on Admin → Health, which has the chart under its numbers (owner,
    2026-12-02), at a laptop's width."""
    from libs.db import database

    base, email, _ = site
    page = browser.new_context(**STILL, viewport={"width": 1280, "height": 900}).new_page()
    _sign_up(page, base, email, capsys)
    _onboard(page)
    database().users.update_one({"email": email}, {"$set": {"is_admin": True}})
    page.reload()
    page.locator(".menu .place", has_text="Admin").click()
    page.get_by_role("button", name="Health").click()
    expect(page.get_by_role("heading", name="Jobs found by country")).to_be_visible()
    return page


def _counted_by_country(db) -> tuple[list[str], int]:
    """Eight LinkedIn jobs stored this hour, five in Germany, two in France, one remote; and the thirty
    hours before it counted, each country with its own rhythm. The countries busiest first, and every
    country's count an hour ago."""
    from libs.corpus.repository import CorpusRepository
    from libs.db.models import CountryCount

    corpus = CorpusRepository(db)
    for n, where in enumerate(["Berlin, Germany"] * 5 + ["Paris, France"] * 2 + ["Remote"]):
        corpus.add(url=f"https://www.linkedin.com/jobs/view/{900 + n}", source="linkedin", title="Nurse",
                   location=where)
    rhythm = {"GB": (60, 11, 50), "DE": (50, 7, 40), "FR": (30, 5, 25), "NL": (20, 3, 15), "ES": (10, 2, 9),
              "IT": (8, 1, 5), "PL": (5, 1, 4)}
    hour = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    db[CountryCount.COLLECTION].insert_many([
        {"_id": f"seeded {back} {code}", "hour": hour - timedelta(hours=back), "country": code,
         "jobs": low + (back * step) % spread}
        for back in range(1, 31) for code, (low, step, spread) in rhythm.items()])
    totals = {code: sum(low + (back * step) % spread for back in range(1, 31))
              for code, (low, step, spread) in rhythm.items()}
    totals["DE"], totals["FR"] = totals["DE"] + 5, totals["FR"] + 2
    names = {"GB": "United Kingdom", "DE": "Germany", "FR": "France", "NL": "Netherlands", "ES": "Spain",
             "IT": "Italy", "PL": "Poland"}
    return ([names[code] for code in sorted(totals, key=lambda code: -totals[code])],
            sum(low + step % spread for low, step, spread in rhythm.values()))


def test_a_job_found_somewhere_else_is_brought_in_by_its_link(site, capsys):
    """Add a job, on a phone: a link to a job already here shows it ready for a CV, though it has none
    of their words, and it stays listed there; a link into this server's own network is refused in
    words, and never requested."""
    from libs.db import database
    from libs.db.models import CorpusJob

    base, email, ids = site
    nurse = database()[CorpusJob.COLLECTION].find_one({"_id": ids[TITLES[2]]})["url"]
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        # Opened from the Jobs page, on a phone its + beside the filters, not a place of its own: Jobs stays
        # the place lit in the bar.
        page.get_by_role("button", name="Add a job", exact=True).click()
        expect(page.get_by_label("The job's link")).to_be_visible()
        expect(page.locator(".menu .place[aria-current=page]")).to_have_text("Jobs", use_inner_text=True)

        page.get_by_label("The job's link").fill(nurse)
        page.get_by_role("button", name="Find this job").click()
        expect(page.get_by_text("We already have this job. Here it is.")).to_be_visible()
        card = page.locator("article.job-card").filter(
            has=page.get_by_role("button", name=TITLES[2], exact=True))
        expect(card).to_be_visible()
        expect(card.locator(".why")).to_have_count(0)

        page.get_by_label("The job's link").fill("http://127.0.0.1:9/jobs/1")
        page.get_by_role("button", name="Find this job").click()
        expect(page.get_by_text("That link is not to a public web page.")).to_be_visible()

        page.reload()
        expect(page.get_by_role("heading", name="Jobs you added")).to_be_visible()
        expect(page.get_by_role("button", name=TITLES[2], exact=True)).to_be_visible()
        browser.close()


def test_the_notifications_open_over_the_page(site, capsys):
    """The Jobs tab row was a `nav`, and the top bar's rule (sticky, opaque, over the page) caught it, so
    it sat across the open notifications (owner's screenshot, 2026-11-03). What is on top at the panel's
    middle row must be the panel, whatever the page has under it."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 1490, "height": 860}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        expect(page.locator("article.job-card").first).to_be_visible()
        page.locator(".bell").click()
        panel = page.get_by_role("dialog", name="Updates")
        expect(panel).to_be_visible()
        covered = page.evaluate("""() => {
            const box = document.querySelector(".bell-panel").getBoundingClientRect();
            const y = box.top + box.height / 2;
            return [0.1, 0.3, 0.5, 0.7, 0.9].map((at) => box.left + box.width * at)
              .filter((x) => !document.elementFromPoint(x, y).closest(".bell-panel"))
              .map((x) => document.elementFromPoint(x, y).outerHTML.slice(0, 80));
        }""")
        assert covered == [], f"over the notifications: {covered}"
        browser.close()


def test_the_menu_in_order_at_every_size_and_what_each_place_is_for(site, capsys):
    """One menu at every size (owner, 2026-12-03): on a laptop a sidebar, every place by its name, Applied
    with its count, and at its foot the theme over their account, by their name (owner, 2026-12-11), whose
    small menu has Help and support, Discord, Settings and Sign out, in that order; Help a page of its own
    there, not a circle up top; Admin for an admin only, showing what was sent from Help. On a tablet and a
    phone on its side, a rail with every place and no account tab; on the smallest phone, four places and the
    account."""
    from libs.db import database

    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 1280, "height": 860}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        menu = page.locator(".menu")
        places = menu.locator(".menu-places .place-name")
        # My documents before Alerts: the owner's order (2026-11-22). Saved, its own place (2026-12-04).
        expect(places).to_have_text(
            ["Jobs", "Saved", "Applied", "Map", "My search", "My documents", "Notifications"])
        _the_account_at_the_foot(page, database().users.find_one({"email": email})["full_name"])

        card = page.locator("article.job-card").filter(
            has=page.get_by_role("button", name=TITLES[0], exact=True))
        _mark_applied(page, card)
        expect(page.get_by_text(f"Applied: {TITLES[0]}")).to_be_visible()
        applied = menu.get_by_role("link", name="Applied")
        expect(applied.locator(".place-count")).to_have_text("1")
        applied.click()
        expect(page.get_by_role("heading", name="You applied to 1 job")).to_be_visible()
        expect(page.get_by_role("button", name=TITLES[0], exact=True)).to_be_visible()

        # Help and support, a page at the foot of the menu, over no other page and not in Settings.
        menu.get_by_role("button", name="Account").click()
        menu.get_by_role("link", name="Settings").click()
        expect(page.get_by_role("heading", name="Help and support")).to_have_count(0)
        _help_with_the_members_chat(page)
        page.get_by_text("How are my jobs chosen?").click()
        expect(page.get_by_text("A job shows up when one of your green words is in it")).to_be_visible()
        # The rest of the questions a tap away (owner, 2026-12-07: "collapse them and offer an extension").
        questions = page.locator(".answers details")
        first = questions.count()
        page.get_by_role("button", name=re.compile("^Show all")).click()
        expect(questions).not_to_have_count(first)
        page.get_by_label("Subject").fill("My CV shows the wrong city")
        page.get_by_label("Message").fill("It says Berlin, but I moved to Paris last month.")
        page.get_by_role("button", name="Send message").click()
        expect(page.get_by_role("heading", name="Message received")).to_be_visible()
        # The receipt says where the reply goes.
        expect(page.get_by_role("status").filter(has_text=email)).to_be_visible()

        database().users.update_one({"email": email}, {"$set": {"is_admin": True}})
        page.reload()
        expect(places).to_have_text(
            ["Jobs", "Saved", "Applied", "Map", "My search", "My documents", "Notifications", "Admin"])
        menu.get_by_role("link", name="Admin").click()
        page.get_by_role("button", name="Messages").click()
        expect(page.get_by_text("My CV shows the wrong city")).to_be_visible()

        # Their own account, as an operator sees it: online now, and what they do with the site.
        page.get_by_role("button", name="Accounts").click()
        page.get_by_role("cell", name=email, exact=True).click()
        expect(page.locator(".account-seen")).to_contain_text("Last here just now")
        expect(page.get_by_role("heading", name="What they look for")).to_be_visible()
        expect(page.get_by_role("heading", name="Setup")).to_have_count(0)
        if shot := os.environ.get("E2E_SHOT"):
            page.screenshot(path=shot, full_page=True)
        _the_menu_on_a_tablet_and_a_phone(page, base)
        browser.close()


def test_back_closes_what_is_open_before_it_leaves_the_page(site, capsys):
    """Owner, 2026-12-04: "build the android back gesture". On a phone, Back (Android's gesture, the browser's
    button) closes what is open on top, the app's own offer, the account's sheet, Discord's steps opened from
    it, the whole job, the bell's panel, and stays on the page. Closed by its own ×, nothing is left behind
    it, so the next Back leaves the page; a place picked in the account's sheet opens without the site loading
    again, and is one Back from the page it was picked on, the sheet shut."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}, has_touch=True,
                                   is_mobile=True).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        cards = page.locator("article.job-card")
        expect(cards).to_have_count(2)

        def on(path: str) -> None:
            expect(page).to_have_url(f"{base}{path}")
            expect(page.locator("main h1")).to_be_visible()

        bar, more = page.locator(".menu"), page.get_by_role("dialog", name="Account")
        here = urlsplit(page.url).path  # the jobs, where onboarding left them
        opened = (
            (lambda: None, page.get_by_role("dialog", name="Get the Mahoraga app")),
            (lambda: page.get_by_role("button", name="Account", exact=True).click(), more),
            (lambda: page.get_by_role("button", name=TITLES[0], exact=True).click(),
             page.get_by_role("dialog", name=TITLES[0])),
            (lambda: page.locator(".bell").click(), page.get_by_role("dialog", name="Updates")),
        )
        for open_it, shown in opened:
            open_it()
            expect(shown).to_be_visible()
            page.go_back()
            expect(shown).to_have_count(0)
            on(here)
            expect(cards).to_have_count(2)

        # One opening as another closes: Discord from the account's sheet, one Back away. It opens whole: its
        # last row, Sign out, in sight with "Get the app" above it (owner, 2026-12-11: "easy for users to see
        # and use").
        page.get_by_role("button", name="Account", exact=True).click()
        expect(more.get_by_role("button", name="Sign out")).to_be_in_viewport(ratio=1)
        more.get_by_role("button", name="Discord").click()
        discord = page.get_by_role("dialog", name="Join us on Discord")
        expect(discord).to_be_visible()
        page.go_back()
        expect(discord).to_have_count(0)
        on(here)

        # Shut by its ×: the next Back is the page's own.
        bar.get_by_role("link", name="Applied").click()
        on("/applied")
        bar.get_by_role("link", name="Jobs").click()
        on("/jobs")
        page.get_by_role("button", name="Account", exact=True).click()
        more.get_by_role("button", name="Close").click()
        expect(more).to_have_count(0)
        page.go_back()
        on("/applied")

        # Picked in the account's sheet, a place opens in the site as one on the bar does, not the whole site
        # loaded again: a link in a sheet was the browser's, its loading bar and a blank screen (owner,
        # 2026-12-08).
        page.evaluate("window.__stayed = true")
        page.get_by_role("button", name="Account", exact=True).click()
        more.get_by_role("link", name="My search").click()
        on("/words")
        assert page.evaluate("window.__stayed === true"), "the site was loaded again"
        page.go_back()
        on("/applied")
        expect(more).to_have_count(0)
        browser.close()


def _drag(page, top, to_y: float, *, mouse: bool = False) -> None:
    """A finger put down near the top left of `top` and moved straight up or down to `to_y`, as a phone's
    screen sends it, then lifted; or a mouse's button held down."""
    box = top.bounding_box()
    x, y = box["x"] + 24, box["y"] + 10
    if mouse:
        page.mouse.move(x, y)
        page.mouse.down()
        for step in range(1, 11):
            page.mouse.move(x, y + (to_y - y) * step / 10)
        page.mouse.up()
        return
    cdp = page.context.new_cdp_session(page)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    for step in range(1, 11):
        cdp.send("Input.dispatchTouchEvent",
                 {"type": "touchMove", "touchPoints": [{"x": x, "y": y + (to_y - y) * step / 10}]})
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    cdp.detach()


def _swipe(page, from_x: float, to_x: float, y: float = 500) -> None:
    """A finger put down at `from_x` and drawn straight across to `to_x`, as a phone's screen sends it, then
    lifted."""
    cdp = page.context.new_cdp_session(page)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": from_x, "y": y}]})
    for step in range(1, 11):
        cdp.send("Input.dispatchTouchEvent",
                 {"type": "touchMove", "touchPoints": [{"x": from_x + (to_x - from_x) * step / 10, "y": y}]})
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    cdp.detach()


def test_on_a_phone_a_finger_drags_sheets_and_the_maps_jobs_and_swipes_between_tabs(site, capsys):
    """Owner, 2026-12-08: "drag them down or fully up with a draggable from the top of the modal ... just like
    all the mobile applications have", and the map "takes up the entire screen and we can drag up to see the
    jobs and search and filter and drag down to see the whole screen again". On a phone, a sheet dragged down
    by its top shuts; a tall one opens part way and is dragged up to all of it, by a mouse or a trackpad too
    (an iPad's, a narrow window's), whose pointer leaves the grip at its first move: the sheet never moved and
    the click above it shut it (2026-12-08). Drawn down by what is in it, a sheet scrolled down scrolls back,
    and one at its top shuts (owner, 2026-12-11: "if you're on top of the page and you drag down"). The map's
    jobs are off the screen until their drawer is dragged up, open from there, and go again dragged down, by
    anywhere on it as a sheet is (owner, 2026-12-12: "drag the bottom modal down from anywhere"); the search
    taken brings them up. And the tabs, swiped between and each kept where it was left
    (`_between_the_tabs`)."""
    base, email, _ = site
    height = 844
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": height}, has_touch=True,
                                   is_mobile=True).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        offer = page.get_by_role("dialog", name="Get the Mahoraga app")
        expect(offer).to_be_visible()
        _drag(page, offer, height)
        expect(offer).to_have_count(0)

        page.goto(f"{base}/notifications")
        page.get_by_role("button", name="New notification").click()
        alert = page.get_by_role("dialog", name="New notification")
        expect(alert).to_be_visible()
        below = alert.evaluate("(sheet) => sheet.getBoundingClientRect().bottom - innerHeight")
        assert below > 50, "the premise: a sheet taller than it opens at, some of it below the screen"
        body = alert.locator(".sheet-body")
        top = alert.evaluate("(sheet) => sheet.getBoundingClientRect().top")
        body.evaluate("(body) => { body.scrollTop = 40; }")
        assert body.evaluate("(body) => body.scrollTop") == 40, "the premise: what is in it scrolls"
        _drag(page, body, height)
        expect(alert).not_to_have_class(re.compile(r"\bshutting\b"))
        page.wait_for_function("(body) => body.scrollTop === 0", arg=body.element_handle())
        assert alert.evaluate("(sheet) => sheet.getBoundingClientRect().top") == top, "scrolled, it moved"
        _drag(page, alert, 0, mouse=True)
        expect(alert).to_be_visible()
        page.wait_for_function("(sheet) => sheet.getBoundingClientRect().bottom <= innerHeight + 1",
                               arg=alert.element_handle())
        _drag(page, body, height)
        expect(alert).to_have_count(0)

        page.locator(".menu").get_by_role("link", name="Map").click()
        jobs = page.get_by_role("region", name="The world").locator(".map-job")
        expect(jobs).to_have_count(len(TITLES))
        expect(jobs.first).not_to_be_in_viewport()
        # Up by where it says the map is, a row of buttons, not by its grip: a drag there taps none of them.
        _drag(page, page.get_by_role("navigation", name="Where on the map"), 0)
        expect(jobs.first).to_be_in_viewport()
        title = jobs.first.locator("strong").inner_text()
        jobs.first.tap()
        expect(page.get_by_role("dialog", name=title)).to_be_visible()
        page.go_back()
        expect(page.get_by_role("dialog")).to_have_count(0)
        # Down by its list, at its top.
        _drag(page, page.get_by_role("region", name="The world"), height)
        expect(jobs.first).not_to_be_in_viewport()
        page.get_by_label("Job title or town").tap()
        expect(jobs.first).to_be_in_viewport()
        _between_the_tabs(page, base)
        browser.close()


def _between_the_tabs(page, base: str) -> None:
    """A tab's page swiped sideways opens the tab beside it (owner, 2026-12-12: "a swipe to the side just
    like instagram or tiktok"), but never from the map's board, which a finger moves. A tab opened again, by
    the bar or by a swipe, is where it was left (owner, the same day: "build the scroll memory too"), and the
    tab open, tapped again, goes back to its top, as a phone's own apps do. With motion on, a page the finger
    draws right goes past the screen's right side, and the phone laid the whole page out again that wide at
    every move, cards and all: 610px on a 390px screen (2026-12-16)."""
    bar = page.locator(".menu")
    bar.get_by_role("link", name="Jobs").click()
    expect(page.locator("article.job-card").first).to_be_visible()
    _swipe(page, 330, 60)
    expect(page).to_have_url(f"{base}/bookmarks")
    page.emulate_media(reduced_motion="no-preference")
    cdp = page.context.new_cdp_session(page)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": 60, "y": 500}]})
    for step in range(1, 11):
        cdp.send("Input.dispatchTouchEvent",
                 {"type": "touchMove", "touchPoints": [{"x": 60 + 20 * step, "y": 500}]})
    page.wait_for_function("() => document.querySelector('main').getBoundingClientRect().left > 100")
    assert page.evaluate("innerWidth") == 390, "the page was laid out again wider under the finger"
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    cdp.detach()
    expect(page).to_have_url(f"{base}/jobs")
    page.emulate_media(reduced_motion="reduce")

    page.set_viewport_size({"width": 390, "height": 560})
    page.evaluate("scrollTo(0, 300)")
    page.wait_for_function("() => scrollY > 0")
    down = page.evaluate("scrollY")
    for back in (lambda: bar.get_by_role("link", name="Jobs").click(), lambda: _swipe(page, 60, 330, y=300)):
        bar.get_by_role("link", name="Saved").click()
        expect(page).to_have_url(f"{base}/bookmarks")
        back()
        expect(page).to_have_url(f"{base}/jobs")
        page.wait_for_function("(y) => scrollY === y", arg=down)
    bar.get_by_role("link", name="Jobs").tap()
    page.wait_for_function("() => scrollY === 0")

    bar.get_by_role("link", name="Map").click()
    expect(page.get_by_role("region", name="The world").locator(".map-job")).to_have_count(len(TITLES))
    _swipe(page, 60, 330, y=200)
    assert urlsplit(page.url).path == "/map", "a finger moving the map turned to another tab"


def _the_account_at_the_foot(page, name: str) -> None:
    """A laptop's foot: the theme, then their account by their name; its small menu in the owner's order
    (2026-12-11: "sign out button ... right at the bottom, then above it add settings, then discord then
    support"), shut by a click anywhere else."""
    menu = page.locator(".menu")
    expect(menu.locator(".menu-foot .place-name")).to_have_text([name])
    menu.get_by_role("button", name="Account").click()
    expect(menu.locator(".account-menu")).to_be_visible()
    expect(menu.locator(".account-menu").locator("a, button")).to_have_text(
        ["Help and support", "Discord", "Settings", "Sign out"])
    page.locator("main h1").click()
    expect(menu.locator(".account-menu")).to_be_hidden()


def _the_menu_on_a_tablet_and_a_phone(page, base: str) -> None:
    """A tablet, and a phone on its side: every place on the rail, a tap away, with no account tab, and
    nothing on it over anything else. The smallest phone: the four places and the account fit, each a whole
    word, Saved among them and Alerts in the account's sheet (2026-12-04), an admin's Admin there (owner,
    2026-11-17), and no bar over the page: its title at the top of the screen, with the bell beside its words
    and not over them (owner, 2026-12-12: "don't build the top bar, remove it")."""
    menu = page.locator(".menu")
    shown = menu.locator(".place:visible .place-short")
    everything = ["Jobs", "Saved", "Applied", "Map", "Search", "Docs", "Notifications", "Admin", "Account"]
    for width, height in ((820, 1180), (844, 390)):
        page.set_viewport_size({"width": width, "height": height})
        page.goto(f"{base}/jobs")
        expect(shown).to_have_text(everything, use_inner_text=True)
        expect(menu.get_by_role("group", name="Theme")).to_be_visible()
        expect(menu.locator(".account-tab")).to_be_hidden()
        assert page.evaluate(FAULTS) == NO_FAULTS, f"the rail at {width}x{height}"
    # The account's menu beside the rail, whole, though the rail scrolls and cuts off what stands outside it.
    account = menu.get_by_role("button", name="Account")
    account.click()
    menu.get_by_role("link", name="Help and support").click()
    expect(page.get_by_role("heading", name="Help and support", level=1)).to_be_visible()
    expect(account).to_have_class(re.compile(r"\bon\b"))

    page.set_viewport_size({"width": 320, "height": 640})
    page.goto(f"{base}/#/")
    expect(shown).to_have_text(["Jobs", "Saved", "Applied", "Map", "Account"], use_inner_text=True)
    assert page.evaluate("""() => [...document.querySelectorAll(".menu .place")]
        .filter((tab) => tab.getClientRects().length).every((tab) => {
            const word = tab.querySelector(".place-short");
            return word.scrollWidth <= word.clientWidth
                && tab.getBoundingClientRect().right <= innerWidth;
        })"""), "a word cut short, or a tab past the screen's edge"
    page.get_by_role("button", name="Account", exact=True).click()
    expect(page.get_by_role("dialog", name="Account").locator(".more-row .place-name")).to_have_text(
        ["My documents", "My search", "Notifications", "Settings", "Admin", "Help and support", "Discord",
         "Sign out"])
    page.keyboard.press("Escape")
    page.evaluate("scrollTo(0, 0)")
    assert page.evaluate("""() => {
        const title = document.querySelector("main h1"), box = title.getBoundingClientRect();
        const bell = document.querySelector(".bell").getBoundingClientRect();
        const words = box.right - parseFloat(getComputedStyle(title).paddingRight);
        return box.top < bell.bottom && words <= bell.left;
    }"""), "a bar over the page, or the bell over its title"


def test_job_cards_carry_none_of_the_description_and_sit_two_to_a_row_on_a_laptop(site, capsys):
    """One column on a phone, two on a laptop, and none of a job's text on its card (owner, 2026-11-21:
    "remove the jobs descriptions, that would make the jobs appear cleaner too")."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 1280, "height": 860}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        cards = page.locator(".jobs article.job-card")
        expect(cards).to_have_count(2)

        first, second = cards.nth(0).bounding_box(), cards.nth(1).bounding_box()
        assert abs(first["y"] - second["y"]) < 1 and second["x"] > first["x"] + first["width"] / 2, (
            "two to a row")
        expect(cards.first).not_to_contain_text("Python, Postgres")

        page.set_viewport_size({"width": 390, "height": 844})
        first, second = cards.nth(0).bounding_box(), cards.nth(1).bounding_box()
        assert abs(first["x"] - second["x"]) < 1 and second["y"] > first["y"], "one to a row"
        browser.close()


def _as_an_installed_app(page) -> None:
    """The stylesheet's rules for the installed app made the page's own: headless Chromium is never one, and
    cannot be told it is (`display-mode` is not among the media it emulates)."""
    page.evaluate("""() => {
      for (const sheet of document.styleSheets) for (const rule of [...sheet.cssRules]) {
        if (rule instanceof CSSMediaRule && rule.conditionText.includes("display-mode: standalone")) {
          for (const inner of rule.cssRules) sheet.insertRule(inner.cssText, sheet.cssRules.length);
        }
      }
    }""")


def _opened(context, base: str, *, kept: bool):
    """A new page of the installed app, with what this device kept or without it, its account and its list
    held until `answer` is called."""
    held, answered = [], []

    def hold(route) -> None:
        if answered:
            route.continue_()
        else:
            held.append(route)

    def answer() -> None:
        answered.append(True)
        for route in held:
            route.continue_()

    page = context.new_page()
    if not kept:
        page.add_init_script("localStorage.removeItem('opened-with')")
    page.route(re.compile(r"/(dashboard|feed)(\?|$)"), hold)
    page.goto(f"{base}/jobs")
    _as_an_installed_app(page)
    return page, answer


def test_the_app_opens_on_their_jobs_from_this_device_before_the_server_answers(site, capsys):
    """Opened again, their jobs are drawn from what this device kept as the site's code starts, and the
    server's list takes their place when it answers (owner, 2026-12-15: "make the first jobs load
    instantly"): they waited for their account and then their list, one answer after the other, a second on
    a phone (2026-12-15). Read again, the list is not drawn as one loading: it faded until the server's had
    come, after the heading had counted to it (owner, 2026-12-16). Filters changed on another device meanwhile
    are the ones the list is read again with. The installed app's opening screen stands until there is a page
    under it, then lets taps through."""
    from libs.db import database
    from services.api.dashboard_routes import JobFilters

    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        context = browser.new_context(**STILL, viewport={"width": 390, "height": 844})
        page = context.new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        expect(page.locator(".jobs .job-card")).to_have_count(2)
        expect(page.locator(".jobs[aria-busy]")).to_have_count(0)
        page.close()

        # The first opening on a device: the opening screen until the server says who this is.
        page, answer = _opened(context, base, kept=False)
        expect(page.locator("#boot")).to_be_visible()
        answer()
        expect(page.locator(".jobs .job-card")).to_have_count(2)
        expect(page.locator("#boot")).to_be_hidden()
        page.locator(".jobs .job-card .title").first.click(trial=True)
        page.close()

        # Every opening after it: their jobs with the server not yet heard from.
        page, answer = _opened(context, base, kept=True)
        expect(page.locator(".jobs .job-card")).to_have_count(2)
        expect(page.locator("#boot")).to_be_hidden()
        page.locator(".jobs .job-card .title").first.click(trial=True)
        expect(page.locator(".jobs[aria-busy]")).to_have_count(1)
        expect(page.locator(".jobs")).to_have_css("opacity", "1")
        answer()
        expect(page.locator(".jobs[aria-busy]")).to_have_count(0)
        expect(page.locator(".jobs .job-card")).to_have_count(2)
        page.close()

        # A search saved on another device since: the list is read again with it once the server says so.
        database().users.update_one({"email": email},
                                    {"$set": {"job_filters": JobFilters(q="Senior").model_dump()}})
        page, answer = _opened(context, base, kept=True)
        expect(page.locator(".jobs .job-card")).to_have_count(2)
        answer()
        expect(page.locator(".jobs .job-card")).to_have_count(1)
        expect(page.locator(".jobs .job-card .title")).to_have_text(TITLES[1])
        browser.close()


def test_a_made_cv_is_still_there_after_a_refresh_in_applied_and_in_my_documents(site, capsys):
    """Made once, there again: the card says a CV was made and opens it, Applied offers it, and My documents
    lists it with the room it takes until its bin is answered. This one was made before pages were kept
    (2026-12-09), written straight into the database: opened, it is its download and nothing to change."""
    from libs.db import database, insert, now
    from libs.db.models import BuiltDocument

    base, email, ids = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 1280, "height": 860}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)

        def card():
            return page.locator("article.job-card").filter(
                has=page.get_by_role("button", name=TITLES[0], exact=True))

        user = database().users.find_one({"email": email})
        insert(database(), BuiltDocument(id=900_101, user_id=user["_id"], job_id=ids[TITLES[0]], kind="cv",
                                         mode="ai", filename="cv.pdf", content=b"%PDF-1.4 kept", size=13,
                                         saved=True, created_at=now()))

        page.reload()
        _applying(page, card())
        expect(card().get_by_role("button", name="Open your CV")).to_be_visible()
        expect(card().get_by_role("button", name="Open your cover letter")).to_have_count(0)

        _mark_applied(page, card())
        expect(page.get_by_text(f"Applied: {TITLES[0]}")).to_be_visible()
        page.goto(f"{base}/#/applied")
        page.get_by_role("button", name="Open your CV").click()
        opened = page.locator("dialog.sheet.wide")
        expect(opened.get_by_role("link", name="Download")).to_have_attribute(
            "href", "/documents/build/900101/file")
        expect(opened.get_by_role("button", name="Edit")).to_have_count(0)
        opened.get_by_role("button", name="Close").click()

        page.goto(f"{base}/#/documents")
        expect(page.get_by_text(re.compile(r"MB of 5\.0 MB used"))).to_be_visible()
        made = page.locator(".made-list li")
        expect(made).to_contain_text(TITLES[0])
        made.get_by_role("button", name=re.compile("^Delete ")).click()
        page.get_by_role("dialog", name="Delete this one?").get_by_role("button", name="Delete").click()
        expect(page.get_by_text("None yet.")).to_be_visible()
        browser.close()


def test_a_cv_being_made_is_said_on_every_page_after_a_refresh_and_on_applied_until_it_is_ready(
        site, capsys, monkeypatch):
    """Owner, 2026-11-19: a CV being made was seen only on its own button, so a refresh, or its job moving to
    Applied, made it vanish while it was still being written, and people press again. It is said above every
    page until it is ready, Applied says it too and has the Make buttons Jobs has, and ready, a notice opens
    it over the page (owner, 2026-12-09: seen before it is downloaded) and says what the AI account has left,
    read then: a ChatGPT plan's limits as a Claude one's are."""
    import json

    from libs.db import database, insert, now
    from libs.db.models import BuiltDocument, QueueJob
    from libs.llm import accounts, limits
    from libs.secrets import SecretStore

    monkeypatch.setattr(limits, "read", lambda kind, blob, **kw: [
        limits.Window("five_hour", "5-hour limit", 37.0, None)] if kind == "codex_login" else [])
    base, email, ids = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 1280, "height": 860}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        db = database()
        user = db.users.find_one({"email": email})["_id"]
        chatgpt = SecretStore(db).add(user, "codex_login", json.dumps({"auth.json": "{}"}),
                                      label="ChatGPT Plus · jordan@example.com")
        accounts.use(db, user, str(chatgpt))
        # Asked for and being written, as the worker holds it: claimed just now, so this test's own worker
        # leaves it be.
        job = ids[TITLES[0]]
        build = insert(db, QueueJob(lane="docgen", user_id=user, dedup_key=f"ai:cv:{job}", state="claimed",
                                    payload={"job_id": job, "kind": "cv", "mode": "ai"},
                                    claimed_at=now(), claimed_by="elsewhere"))

        page.reload()
        making = page.locator(".making-now")
        expect(making).to_have_text(f"Making your CV for {TITLES[0]}…")
        card = page.locator("article.job-card").filter(
            has=page.get_by_role("button", name=TITLES[0], exact=True))
        _applying(page, card)
        expect(card.get_by_role("button", name="Making your CV…")).to_be_disabled()

        _mark_applied(page, card)
        page.goto(f"{base}/#/documents")
        expect(making).to_be_visible()
        page.goto(f"{base}/#/applied")
        applied = page.locator("article.job-card")
        expect(applied.get_by_role("button", name="Making your CV…")).to_be_disabled()
        expect(making).to_be_visible()
        # A job marked applied can still have its documents made, as on Jobs (owner, 2026-11-19).
        expect(applied.get_by_role("button", name="Make my cover letter")).to_be_enabled()

        # Made: what the worker writes.
        insert(db, BuiltDocument(id=build.id, user_id=user, job_id=job, kind="cv", mode="ai",
                                 filename="cv.pdf", content=b"%PDF-1.4 made", size=13, saved=True,
                                 tokens=5400))
        db[QueueJob.COLLECTION].update_one({"_id": build.id},
                                           {"$set": {"state": "done", "finished_at": now()}})

        expect(making).to_have_count(0)
        expect(applied.get_by_role("button", name="Open your CV")).to_be_visible()
        expect(applied.get_by_role("button", name="Make my CV again")).to_be_enabled()
        notice = page.locator(".toast")
        expect(notice).to_contain_text(f"Your CV for {TITLES[0]} is ready.")
        expect(notice).to_contain_text("ChatGPT 5-hour limit: 37% used")
        notice.get_by_role("button", name="View").click()
        opened = page.locator("dialog.sheet.wide")
        expect(opened.get_by_role("link", name="Download")).to_have_attribute(
            "href", f"/documents/build/{build.id}/file")
        opened.get_by_role("button", name="Close").click()
        page.goto(f"{base}/#/settings")
        expect(page.locator(".ai-accounts li")).to_contain_text("5-hour limit: 37% used")
        browser.close()


# A CV in the markup every look lays out (libs/templates/README.md), and the header code writes above it.
MADE_HEADER = ('<div class="cv-header">\n<div class="cv-name">Jordan Ellery</div>\n<div class="cv-contact">'
               '<span>07700 900123</span><span><a href="mailto:jordan@example.com">jordan@example.com</a>'
               '</span><span>Leeds, UK</span></div>\n</div>\n<hr class="header-rule">')
MADE_BODY = ('<p class="profile">Backend engineer with eight years building payment systems in Python.</p>\n'
             '<div class="section"><div class="section-title">Experience</div>\n'
             '<div class="entry"><div class="entry-head"><div class="entry-title">Senior Backend Engineer, '
             'Northwind Payments</div><div class="entry-date">2021 to now</div></div>\n'
             "<ul><li>Led the rebuild of the billing service, cutting failed invoices from 2.1% to 0.3%.</li>"
             "<li>Designed a ledger API used by six teams, with no double charges since launch.</li></ul>"
             "</div></div>")


def _a_made_cv(db, user_id, job_id: int, *, jobs: int = 1, photo: bool = False) -> int:
    """A CV as the worker keeps one, with no AI to write it: its body assembled into a look's page, printed by
    the worker's own Chrome and kept with the page it was printed from. With so many `jobs` in it: twenty
    take a second page. With `photo`, its header is the worker's for a person whose photo is on."""
    import types

    from libs import templates
    from libs.db import insert, now
    from libs.db.models import BuiltDocument
    from services.docgen import build, pdf

    look = templates.of_kind("cv")[0]
    header = MADE_HEADER if not photo else build.prepare(
        "cv", user=types.SimpleNamespace(full_name="Jordan Ellery", links=[]), look=look, photo=True,
        job=types.SimpleNamespace(title="Backend Engineer", company="Northwind", location="Leeds",
                                  description=""),
        documents={"cv": ["Jordan Ellery\n07700 900123 | jordan@example.com | Leeds, UK\n"]}).header
    request = types.SimpleNamespace(name="Jordan Ellery", kind="cv", look=look, header=header)
    job = MADE_BODY[MADE_BODY.index('<div class="entry">'):MADE_BODY.rindex("</div>")]
    body = MADE_BODY.replace(job, job * jobs)
    page = build.assemble(request, body)
    document, report = pdf.fitted(page, kind="cv", headings=build.headings(body))
    return insert(db, BuiltDocument(id=900_201, user_id=user_id, job_id=job_id, kind="cv", mode="ai",
                                    filename="cv.pdf", content=document, size=len(document), saved=True,
                                    html=pdf.scaled(page, report.scale), pages=report.pages,
                                    created_at=now())).id


def _words(document: bytes) -> str:
    """What a PDF says, with no white space in it: where its lines break is not what it says."""
    import io

    import pypdf

    pages = pypdf.PdfReader(io.BytesIO(document)).pages
    return "".join("".join(page.extract_text() for page in pages).split())


def test_a_made_cv_is_read_changed_and_saved_in_the_site_on_a_phone_and_on_a_laptop(site, capsys):
    """Owner, 2026-12-09: "allow users to view and edit cv and cover letters before they download it ... with
    confirmation before saving ... saves without changing or manipulating anything about the document, other
    than the changes ... on phone and laptop". On a phone, from My documents: the page its PDF was printed
    from, all of its width in sight and in the font it is printed in; tapped, big enough to read; typed in,
    and saved only once that is answered, after which the download is the same CV with the typed word in it
    and its look as it was. On a laptop, from the job's card, at its printed size and as its pages (owner that
    evening: "see the pages just like we do with word or google doc"): where the first page ends is marked, as
    many ends as the worker's own print of it has; Edit sends the keys to the page with nothing clicked first;
    left with a change nobody kept, it asks, and given up, nothing was changed."""
    from libs.db import database

    base, email, ids = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        db = database()
        made = _a_made_cv(db, db.users.find_one({"email": email})["_id"], ids[TITLES[0]], jobs=20)

        def kept() -> dict:
            return db.built_documents.find_one({"_id": made})

        page.goto(f"{base}/#/documents")
        page.locator(".made-list .made-open").click()
        _read_and_changed_on_a_phone(page, kept)

        page.set_viewport_size({"width": 1280, "height": 860})
        page.goto(base)
        card = page.locator("article.job-card").filter(
            has=page.get_by_role("button", name=TITLES[0], exact=True))
        _applying(page, card)
        card.get_by_role("button", name="Open your CV").click()
        _left_with_a_change_nobody_kept(page, kept)
        browser.close()


def _read_and_changed_on_a_phone(page, kept) -> None:
    first = kept()
    opened = page.locator("dialog.sheet.wide")
    paper = opened.locator(".doc-paper")
    name = paper.locator(".cv-name")
    expect(name).to_have_text("Jordan Ellery")
    page.wait_for_function(
        "[...document.fonts].some((face) => face.family.includes('Doc ') && face.status === 'loaded')")
    whole = paper.bounding_box()
    assert whole["x"] >= 0 and whole["x"] + whole["width"] <= 390, f"all of its width in sight: {whole}"
    assert page.evaluate(FAULTS) == NO_FAULTS

    tall = name.bounding_box()["height"]
    paper.click()
    expect(opened.locator(".doc-paper.reflow")).to_have_count(1)
    assert name.bounding_box()["height"] > 2 * tall, "tapped, its words are big enough to read"
    big = paper.bounding_box()
    assert big["x"] >= 0 and big["x"] + big["width"] <= 390, f"and none of them off the screen: {big}"
    assert page.evaluate(FAULTS) == NO_FAULTS

    opened.get_by_role("button", name="Edit").click()
    paper.locator(".entry-title").first.click()
    page.keyboard.type("Zq7typed")
    opened.get_by_role("button", name="Save").click()
    asked = page.get_by_role("dialog", name="Save your changes?")
    expect(asked).to_be_visible()
    assert kept()["html"] == first["html"], "nothing is saved before that is answered"
    asked.get_by_role("button", name="Save").click()
    # Printed again by a real browser: a third of a second, and many of them on a machine doing other work.
    expect(opened.get_by_role("link", name="Download")).to_be_visible(timeout=30_000)
    expect(paper).to_contain_text("Zq7typed")
    with page.expect_download() as download:
        opened.get_by_role("link", name="Download").click()
    printed = _words(pathlib.Path(download.value.path()).read_bytes())
    assert printed.replace("Zq7typed", "") == _words(first["content"]), "the same CV, and the word typed in"
    assert kept()["html"].split("<body>")[0] == first["html"].split("<body>")[0], "its look as it was"
    opened.get_by_role("button", name="Close").click()


def _left_with_a_change_nobody_kept(page, kept) -> None:
    saved = kept()
    opened = page.locator("dialog.sheet.wide")
    paper = opened.locator(".doc-paper")
    expect(paper.locator(".cv-name")).to_be_visible()
    # A sheet of A4 is 793.7 px across, which the browser lays out as 794.
    drawn = paper.evaluate("(sheet) => sheet.getBoundingClientRect().width / sheet.offsetWidth")
    assert round(drawn, 2) == 1, "at its printed size where there is room"
    assert saved["pages"] == 2, "the premise: a CV the worker printed on two pages"
    expect(paper.locator("[part=page-end]")).to_have_count(saved["pages"] - 1)
    opened.get_by_role("button", name="Edit").click()
    page.keyboard.type("Never9kept")
    expect(paper).to_contain_text("Never9kept")
    page.keyboard.press("Escape")
    asked = page.get_by_role("dialog", name="Save your changes?")
    expect(asked).to_be_visible()
    expect(opened).to_be_visible()
    asked.get_by_role("button", name="Don't save").click()
    expect(opened).to_have_count(0)
    assert kept()["html"] == saved["html"], "given up, nothing was changed"


def _photo() -> list[dict]:
    """A picture to pick as their photo: shapes, not a face, a blue ground and a light oval where a head
    would be."""
    import io

    from PIL import Image, ImageDraw

    shapes = Image.new("RGB", (900, 1200), (40, 90, 200))
    ImageDraw.Draw(shapes).ellipse((250, 200, 650, 700), fill=(240, 200, 170))
    picked = io.BytesIO()
    shapes.save(picked, "JPEG", quality=90)
    return [{"name": "me.jpg", "mimeType": "image/jpeg", "buffer": picked.getvalue()}]


_A_PHOTO = _photo()


def test_their_photo_stays_on_their_device_and_goes_into_the_cv_they_download(site, capsys):
    """Owner, 2026-12-10: a photo on a CV for the countries that expect one, and "we do not want to store
    personal data, and we avoid it if possible at all times". Switched on and picked in My documents, the
    photo is in the box of a CV made with one, as it is opened and in the PDF that downloads, whose words are
    the ones printed; no request ever carries it to the server, and signing out takes it off the device."""
    import io

    from pypdf import PdfReader

    from libs.db import database

    base, email, ids = site
    with sync_api.sync_playwright() as playwright:
        browser, _, page = _someone(playwright, site, capsys)
        sent: list[bytes] = []
        page.on("request", lambda request: sent.append(request.post_data_buffer or b""))
        page.goto(f"{base}/#/documents")
        # In sight with the switch off, and picked, their CVs are as they were: the switch alone puts it on
        # them (owner, 2026-12-10: "make it appear, and only use the turn on button for usage").
        switch = page.locator(".photo-pick").get_by_role("switch")
        expect(switch).not_to_be_checked()
        page.locator(".photo-pick input[type=file]").set_input_files(files=_A_PHOTO)
        expect(page.locator(".photo-frame img")).to_be_visible()
        db = database()
        assert not db.users.find_one({"email": email}).get("cv_photo"), "a photo picked is not the switch"
        switch.click()
        expect(switch).to_be_checked()

        user = db.users.find_one({"email": email})
        assert user["cv_photo"] is True, "the switch is kept"
        made = _a_made_cv(db, user["_id"], ids[TITLES[0]], photo=True)
        page.goto(f"{base}/#/jobs")
        page.goto(f"{base}/#/documents")
        page.locator(".made-list .made-open").click()
        opened = page.locator("dialog.sheet.wide")
        expect(opened.locator(".doc-paper .cv-photo")).to_have_css("background-image",
                                                                   re.compile("data:image/jpeg"))
        with page.expect_download() as download:
            opened.get_by_role("link", name="Download").click()
        document = pathlib.Path(download.value.path()).read_bytes()

        images = [image.image for each in PdfReader(io.BytesIO(document)).pages for image in each.images]
        assert [image.size for image in images] == [(450, 600)], "their photo, in the stand-in's place"
        photo = images[0].convert("RGB")
        middle, corner = photo.getpixel((225, 260)), photo.getpixel((5, 5))
        assert middle[0] > 200 and corner[2] > 150, f"the photo they picked: {middle}, {corner}"
        assert _words(document) == _words(db.built_documents.find_one({"_id": made})["content"])
        carried = [body for body in sent if b"\xff\xd8\xff" in body or b"/9j/" in body]
        assert not carried, "the photo went to the server"

        page.goto(f"{base}/#/settings")
        _sign_out(page)
        expect(page.locator(".landing")).to_be_visible()
        assert page.evaluate("localStorage.getItem('cv-photo')") is None, "signed out, it is off the device"
        browser.close()


def test_a_person_picks_how_their_cvs_and_letters_look_and_it_stays_picked(site, capsys):
    """My documents shows the look of each kind in use; Change opens the shelf, the most popular first and
    then every sector, each look a picture of itself; a tap picks one, and it stays picked (owner,
    2026-11-07). On a phone, and nothing runs off its screen. That the next document is made in the pick
    is `test_document_builds`: making documents on the site is paused (2026-11-08)."""
    from libs import templates

    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844},
                                   accept_downloads=True).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)

        page.goto(f"{base}/#/documents")
        looks = page.locator("section.card").filter(
            has=page.get_by_role("heading", name="How your CVs and cover letters look"))
        expect(looks.locator(".look-name")).to_have_text(["Meridian", "Meridian"])
        _documents_in_order(page)
        _the_sheet_opens_drawn(page, templates)

        sheet = page.get_by_role("dialog", name="Pick how your CVs look")
        expect(sheet.locator(".look-group h3")).to_have_text(["Most popular", *templates.SECTORS])
        popular = sheet.get_by_role("region", name="Most popular").locator(".look-card")
        expect(popular).to_have_count(len(templates.POPULAR["cv"]))
        expect(popular.first).to_have_attribute("aria-pressed", "true")
        # The picture is the look in abstract shapes, the name a block in the look's blue, nothing written.
        picture = popular.first.locator(".picture")
        expect(picture.locator(".cv-name i")).to_be_visible()
        assert picture.locator(".cv-name i").evaluate("shape => getComputedStyle(shape).backgroundColor") \
            == "rgb(0, 51, 153)", "Meridian's name is its blue"
        assert picture.locator("body").inner_text().strip() == "", "a picture has nothing written in it"
        expect(popular.first).to_have_text("Meridian · In use")
        for width in (320, 390):
            page.set_viewport_size({"width": width, "height": 844})
            assert page.evaluate(FAULTS) == NO_FAULTS, f"the shelf at {width}px"

        sheet.get_by_role("region", name="Finance and accounting").get_by_role(
            "button", name="Ledger", exact=True).click()
        said = page.get_by_role("status").filter(has_text="Your CVs will now look like Ledger.")
        expect(said).to_be_visible()
        expect(sheet).to_have_count(0)
        expect(looks.locator(".look-name")).to_have_text(["Ledger", "Meridian"])
        page.reload()
        expect(looks.locator(".look-name")).to_have_text(["Ledger", "Meridian"])
        assert page.evaluate(FAULTS) == NO_FAULTS, "My documents at 390px"

        # One colour for both, beside the looks (owner, 2026-11-17): a tap draws both pictures in it, the
        # looks stay as they were, and it stays picked.
        colours = looks.get_by_role("radiogroup")
        expect(colours.get_by_role("radio", name="Each look's own")).to_have_attribute("aria-checked", "true")
        colours.get_by_role("radio", name="Wine").click()
        expect(looks).to_contain_text("Colour: Wine")
        names = looks.locator(".look .picture .cv-name i")
        expect(names).to_have_count(2)
        expect(names.first).to_have_css("background-color", "rgb(159, 18, 57)")
        expect(names.last).to_have_css("background-color", "rgb(159, 18, 57)")
        page.reload()
        expect(colours.get_by_role("radio", name="Wine")).to_have_attribute("aria-checked", "true")
        expect(looks.locator(".look-name")).to_have_text(["Ledger", "Meridian"])
        browser.close()


def _documents_in_order(page) -> None:
    """What was made for them first, then what it is made from, then how it looks (2026-12-04; the owner's
    order of 2026-11-08 put who they are first)."""
    firsts = page.locator("main section.card").evaluate_all("""cards => cards.map((card) =>
        (card.querySelector(':scope > h2') ?? card.querySelector('label')).innerText.split('\\n')[0])""")
    firsts = [first.strip() for first in firsts]
    assert firsts == ["CVs and cover letters", "What we write them from",
                      "How your CVs and cover letters look"]


def test_my_documents_takes_any_file_by_one_button_and_keeps_the_name_and_links_by_themselves(site, capsys):
    """2026-12-04: one button takes a file, which is their CV until they have one and is asked about after (a
    CV or a cover letter), in one list where each says what it is. Their name and links keep themselves as
    they change, with no Save, and so does the name of someone who leaves the page at once."""
    from libs.db import database
    from libs.db.models import User

    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        page.goto(f"{base}/documents")
        details = page.locator("section.card").filter(
            has=page.get_by_role("heading", name="What we write them from"))
        rows = details.locator(".files li")
        expect(rows).to_have_count(1)
        details.locator("label.drop").locator("input").set_input_files(
            files=[{"name": "letter.txt", "mimeType": "text/plain", "buffer": LETTER.encode()}])
        asked = details.get_by_role("group", name="What is this file?")
        asked.get_by_role("button", name="A cover letter").click()
        expect(asked).to_have_count(0)
        expect(rows).to_have_count(2)
        expect(rows.filter(has_text="letter.txt")).to_contain_text("Cover letter")
        details.get_by_role("button", name="Remove letter.txt").click()
        page.get_by_role("dialog", name="Remove letter.txt?").get_by_role("button", name="Remove it").click()
        expect(rows).to_have_count(1)
        expect(details.get_by_role("button", name=re.compile("^Save"))).to_have_count(0)

        page.get_by_label("Your name").fill("Jordan A. Ellery")
        page.get_by_label("Add to: Your links").fill("github.com/jordan")
        page.get_by_label("Add to: Your links").press("Enter")
        # Left at once: what was typed a moment ago is kept as the page goes.
        with page.expect_response(lambda answer: answer.url.endswith("/onboarding/identity")
                                  and answer.request.method == "PUT"):
            page.locator(".menu").get_by_role("link", name="Jobs").click()
        user = database()[User.COLLECTION].find_one({"email": email})
        assert user["full_name"] == "Jordan A. Ellery"
        assert any("github.com/jordan" in link["url"] for link in user["links"]), user["links"]
        # The name is the menu's too, on the account at a laptop's foot (owner, 2026-12-11), with no reload.
        page.set_viewport_size({"width": 1280, "height": 860})
        expect(page.locator(".account .place-name")).to_have_text("Jordan A. Ellery")
        browser.close()


def _the_sheet_opens_drawn(page, templates) -> None:
    """The sheet opens with every picture in it already drawn, and asks the server for nothing: as frames,
    one request and one document each, ~40 of them took 5-10 s (owner, 2026-11-08)."""
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url) if "/templates" in request.url else None)
    drawn = page.evaluate("""() => new Promise((done) => {
        document.querySelector('[aria-label="Change how your CVs look"]').click();
        requestAnimationFrame(() => requestAnimationFrame(() => {
            const hosts = [...document.querySelectorAll("dialog .picture")];
            done([hosts.length, hosts.filter((host) =>
                host.shadowRoot?.querySelector(".cv-name i")?.getBoundingClientRect().width > 0).length]);
        }));
    })""")
    cards = sum(len(ids) for _, ids in templates.groups("cv"))
    assert drawn == [cards, cards], f"of {cards} pictures, [there, drawn] two frames after the tap: {drawn}"
    assert asked == [], f"opening the sheet asked the server for {asked}"


def test_a_claude_sign_in_shows_its_plans_limits_in_settings(site, capsys, monkeypatch):
    """Owner, 2026-11-14: a Claude plan's 5-hour and weekly limits, under the account in Settings, each
    with how much is used and when it starts again; nearly spent, its bar says so. What Anthropic answers
    is a stand-in here (`tests/test_ai_accounts.py` reads a real answer's shape)."""
    import json

    from libs.db import database
    from libs.llm import limits
    from libs.secrets import SecretStore, generate_key

    monkeypatch.setenv("SECRETS_KEK", f"k1:{generate_key()}")
    monkeypatch.setattr(limits, "read", lambda kind, blob, **kw: [
        limits.Window("five_hour", "5-hour limit", 37.2, datetime(2026, 11, 15, 3, 0, tzinfo=UTC)),
        limits.Window("seven_day", "Weekly limit", 91.0, None)])
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        db = database()
        SecretStore(db).add(db.users.find_one({"email": email})["_id"], "claude_login",
                            json.dumps({".credentials.json": "{}"}), label="Claude Pro · jordan@example.com")

        page.goto(f"{base}/#/settings")
        row = page.locator(".ai-accounts li")
        expect(row).to_contain_text("5-hour limit: 37% used, starts again")
        expect(row).to_contain_text("Weekly limit: 91% used")
        expect(row.locator(".ai-limit .storage-bar span")).to_have_count(2)
        expect(row.locator(".ai-limit .storage-bar span.full")).to_have_count(1)
        assert page.evaluate(FAULTS) == NO_FAULTS, "Settings at 390px"
        browser.close()


def test_an_ai_account_linked_in_settings_is_what_the_make_buttons_were_missing(site, capsys, monkeypatch):
    """CVs and cover letters are written with the person's own AI account (owner, 2026-11-09). Linked in
    Settings, each way in by its provider's mark, in use at once, named and never shown back. A switch is seen
    to move, and the rows stay where they are (owner, 2026-11-10). A Make button pressed without one asks
    for it there, and makes the document once it is linked; one without the file it is written from asks
    for that the same way (2026-12-04). Removed, after a question. The provider's check of the key is a
    stand-in."""
    from libs.credentials import ValidationResult
    from libs.secrets import generate_key

    monkeypatch.setenv("SECRETS_KEK", f"k1:{generate_key()}")
    monkeypatch.setattr("services.api.ai_account_routes.validate_credential",
                        lambda kind, value, **kw: ValidationResult(True))
    key = "sk-ant-api03-" + "Zx9" * 20
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        cards = page.locator("article.job-card")
        _linked_where_it_was_missing(page, cards.first, key)

        page.goto(f"{base}/settings")
        accounts = page.locator("section.card").filter(
            has=page.get_by_role("heading", name="Your AI accounts"))
        for provider in ("Claude", "ChatGPT"):
            tile = accounts.get_by_role("button", name=f"Sign in with {provider}")
            expect(tile).to_be_visible()
            expect(tile.locator(".ai-mark svg path")).to_have_count(1)
        # Not Gemini, by a sign-in or by a key (owner, 2026-11-22: "its not configured").
        expect(accounts.locator(".ai-provider")).to_have_count(2)
        accounts.get_by_text("Use an API key instead").click()
        expect(accounts.get_by_label("Which key").locator("option")).to_have_text(["Claude API key",
                                                                                  "OpenAI API key"])
        accounts.get_by_text("Use an API key instead").click()
        expect(accounts.get_by_text("Gemini")).to_have_count(0)
        rows = accounts.locator(".ai-accounts li")
        expect(rows).to_have_text([re.compile("^Claude API key")])
        expect(rows.first.locator(".ai-mark svg path")).to_have_count(1)
        expect(rows.first).to_contain_text("Writes with claude-haiku-5-5")  # the model Admin picked for it
        expect(accounts.get_by_role("switch", name="Use Claude API key")).to_be_checked()
        assert key not in page.content() and key[-4:] not in accounts.inner_text(), "never shown back"
        assert page.evaluate(FAULTS) == NO_FAULTS, "Settings at 390px"

        # A second goes in use at once. Switching back is seen moving, and moves no row.
        _add_key(accounts, "OpenAI API key", "sk-proj-" + "Qw7" * 12)
        expect(rows).to_have_text([re.compile("^OpenAI API key.*In use"), re.compile("^Claude API key.*Off")])
        accounts.get_by_role("switch", name="Use Claude API key").click()
        expect(accounts.get_by_text("Turning on…")).to_be_visible()
        expect(rows).to_have_text([re.compile("^OpenAI API key.*Off"), re.compile("^Claude API key.*In use")])

        # Their account is no longer what is missing; a cover letter still needs one of theirs, asked for
        # where the button is, and the letter is begun once it is in.
        page.goto(f"{base}/#/")
        _the_letter_asked_for_at_its_button(page, cards.first)

        page.goto(f"{base}/#/settings")
        accounts.get_by_role("switch", name="Use Claude API key").uncheck()
        expect(accounts.get_by_text("Turning off…")).to_be_visible()
        expect(rows).to_have_text([re.compile("^OpenAI API key.*Off"), re.compile("^Claude API key.*Off")])
        rows.filter(has_text="OpenAI API key").get_by_role("button", name="Remove").click()
        sure = page.get_by_role("dialog", name="Remove OpenAI API key?")
        sure.get_by_role("button", name="Remove it").click()
        expect(rows).to_have_text([re.compile("^Claude API key")])
        browser.close()


def _linked_where_it_was_missing(page, card, key: str) -> None:
    """Make my CV with no AI account: one asked for there, a key added in the sheet, and the CV begun."""
    _applying(page, card)
    card.get_by_role("button", name="Make my CV").click()
    asked = page.get_by_role("dialog", name="Link your AI account first")
    asked.get_by_text("Use an API key instead").click()
    asked.get_by_role("textbox", name=re.compile("^Claude API key")).fill(key)
    asked.get_by_role("button", name="Add this key").click()
    expect(asked).to_have_count(0)
    expect(page.locator(".making-now")).to_contain_text("CV")


def _the_letter_asked_for_at_its_button(page, card) -> None:
    """Make my cover letter with no letter of theirs: the letter asked for there, in a sheet, and the document
    begun once it is in, with nothing said in a toast."""
    _applying(page, card)
    card.get_by_role("button", name="Make my cover letter").click()
    asked = page.get_by_role("dialog", name="Upload a cover letter first")
    asked.locator("label.drop").locator("input").set_input_files(
        files=[{"name": "letter.txt", "mimeType": "text/plain", "buffer": LETTER.encode()}])
    expect(asked).to_have_count(0)
    expect(page.locator(".making-now")).to_contain_text("cover letter")
    expect(page.locator(".toast")).to_have_count(0)


def _help_with_the_members_chat(page) -> None:
    """Help and support, a page at the foot of the menu; for a member, with the members' chat on it once the
    owner has given its link (owner, 2026-11-16)."""
    from libs import settings
    from libs.db import database

    chat = "https://chat.example.com/mahoraga-members"
    settings.put(database(), "members_channel_url", chat)
    page.locator(".menu").get_by_role("button", name="Account").click()
    page.locator(".menu").get_by_role("link", name="Help and support").click()
    expect(page.get_by_role("heading", name="Help and support", level=1)).to_be_visible()
    expect(page.get_by_role("link", name="Open the members' chat")).to_have_attribute("href", chat)


def _asked_over_the_open_job(page, view) -> None:
    """The open job offers the documents too, and what one is missing is asked for over it, not behind it:
    the middle of the sheet that asks is its own; closed, the job is still open under it."""
    view.get_by_role("button", name="Make my CV").click()
    asked = page.get_by_role("dialog", name="Link your AI account first")
    expect(asked).to_be_visible()
    assert asked.evaluate("""(box) => {
        const at = box.getBoundingClientRect();
        return box.contains(document.elementFromPoint(at.x + at.width / 2, at.y + at.height / 2));
    }"""), "the sheet that asks is under the open job"
    asked.get_by_role("button", name="Close").click()
    expect(asked).to_have_count(0)
    expect(view).to_be_visible()


def _the_account_asked_for_at_its_button(page, card) -> None:
    """Without an AI account, a Make button asks for one where it was pressed, in a sheet with each way to
    link one (2026-12-04: a toast sent them to Settings). Closed, nothing is begun. In the bell at once too,
    not at its next look a minute on: opening it reloads nothing, so it is there only if the page told the
    bell (owner, 2026-11-10)."""
    card.get_by_role("button", name="Make my cover letter").click()
    asked = page.get_by_role("dialog", name="Link your AI account first")
    for provider in ("Claude", "ChatGPT"):
        expect(asked.get_by_role("button", name=f"Sign in with {provider}")).to_be_visible()
    asked.get_by_role("button", name="Close").click()
    expect(asked).to_have_count(0)
    expect(page.locator(".making-now")).to_have_count(0)
    page.locator(".bell-wrap > button.bell").click()
    expect(page.get_by_role("dialog", name="Updates")).to_contain_text(
        "Link your AI account to make documents")
    page.locator(".bell-wrap > button.bell").click()

def test_the_jobs_filters_narrow_the_list_stay_as_they_were_left_and_clear_back(site, db, capsys):
    """The page opens on "Last 24 hours" beside the search, and every other filter is behind one button, each
    under a heading that says what it is (owner, 2026-11-16: "simplify it"): the list follows each one as it
    is set, the way back to it says how many jobs it holds, and each one that is on is a chip under the search
    that takes it off. They stay as they were left, a reload or another device later (owner, 2026-11-07):
    reloaded the moment the last one changed, before its save would otherwise go. Clearing them keeps the time
    chosen. Job sites are tapped, as many as wanted (owner, 2026-11-24), under "More filters", which a filter
    on there keeps open (owner, 2026-12-08)."""
    from libs.db.models import CorpusJob

    base, email, ids = site
    db[CorpusJob.COLLECTION].update_one({"_id": ids[TITLES[1]]}, {"$set": {"source": "greenhouse"}})
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        expect(page.get_by_role("heading", name="2 jobs match your keywords")).to_be_visible()
        posted = page.get_by_label("Posted")
        expect(posted).to_have_value("24")
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")

        filters = page.get_by_role("dialog", name="Filters")
        page.get_by_role("button", name="Filters").click()
        sites = filters.get_by_role("group", name="Job sites")
        expect(sites).to_have_count(0)
        filters.get_by_role("button", name="More filters").click()
        sites.get_by_role("button", name="Test 1").click()
        expect(page.get_by_role("heading", name="1 job matches your search")).to_be_visible()
        sites.get_by_role("button", name="Greenhouse 1").click()
        expect(page.get_by_role("heading", name="2 jobs match your search")).to_be_visible()
        sites.get_by_role("button", name="Greenhouse 1").click()
        filters.get_by_role("switch", name="Remote jobs only").check()
        filters.get_by_role("button", name="Show 1 job").click()
        expect(filters).to_have_count(0)
        on = page.get_by_role("group", name="Filters on")
        chips = on.get_by_role("button", name=re.compile("^Take off: "))
        expect(chips).to_have_count(2)
        expect(on.get_by_role("button", name="Take off: Remote only")).to_be_visible()
        expect(on.get_by_role("button", name="Take off: Test")).to_be_visible()
        expect(page.get_by_role("button", name="Filters, 2 on")).to_be_visible()

        posted.select_option(label="Last 3 days")
        expect(page.get_by_role("heading", name="1 job matches your search")).to_be_visible()
        page.reload()
        expect(page.get_by_role("heading", name="1 job matches your search")).to_be_visible()
        expect(posted).to_have_value("72")
        page.get_by_role("button", name="Filters").click()
        expect(sites.get_by_role("button", name="Test 1")).to_have_attribute("aria-pressed", "true")
        expect(sites.get_by_role("button", name="Greenhouse 1")).to_have_attribute("aria-pressed", "false")
        expect(filters.get_by_role("switch", name="Remote jobs only")).to_be_checked()
        filters.get_by_role("button", name="Close").click()

        on.get_by_role("button", name="Take off: Remote only").click()
        expect(chips).to_have_count(1)
        on.get_by_role("button", name="Clear all").click()
        expect(page.get_by_role("heading", name="2 jobs match your keywords")).to_be_visible()
        expect(on).to_have_count(0)
        expect(posted).to_have_value("72")
        browser.close()


def test_where_narrows_by_country_then_city_many_of_each_and_stays_after_a_reload(site, db, capsys):
    """Owner, 2026-11-24: "narrow down continent, then country and then city as well, AND we should be able to
    choose multiple of each". A country tapped offers its own cities; a city tapped narrows its country to it,
    and another country tapped beside it adds all of that country. Each is a chip, and they come back after a
    reload."""
    from libs.db import insert, now
    from libs.db.models import CorpusJob, User, UserConfig

    base, email, _ = site
    for title, location, country, city in (("Backend Engineer", "Munich, Germany", "DE", "Munich"),
                                           ("Backend Engineer", "Paris, France", "FR", "Paris")):
        insert(db, CorpusJob(url=f"https://jobs.example.com/{uuid.uuid4()}", source="test", title=title,
                             company="Acme", location=location, country=country, city=city, language="en",
                             first_seen_at=now(), described_at=now(), description=f"{title}. Python."))
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        user = db[User.COLLECTION].find_one({"email": email})
        db[UserConfig.COLLECTION].update_one({"user_id": user["_id"]},
                                             {"$set": {"config.sections.0.locations": ["germany", "france"]}})
        page.reload()
        expect(page.get_by_role("heading", name="4 jobs match your keywords")).to_be_visible()

        page.get_by_role("button", name="Filters").click()
        filters = page.get_by_role("dialog", name="Filters")
        countries, cities = (filters.get_by_role("group", name=name) for name in ("Country", "City"))
        expect(cities.get_by_role("button")).to_have_text(["Berlin 2", "Munich 1", "Paris 1"])
        countries.get_by_role("button", name="Germany 3").click()
        expect(page.get_by_role("heading", name="3 jobs match your search")).to_be_visible()
        expect(cities.get_by_role("button")).to_have_text(["Berlin 2", "Munich 1"])
        cities.get_by_role("button", name="Munich 1").click()
        expect(page.get_by_role("heading", name="1 job matches your search")).to_be_visible()
        countries.get_by_role("button", name="France 1").click()
        expect(page.get_by_role("heading", name="2 jobs match your search")).to_be_visible()
        filters.get_by_role("button", name="Close").click()

        on = page.get_by_role("group", name="Filters on")
        chips = on.get_by_role("button", name=re.compile("^Take off: "))
        expect(chips).to_have_count(3)
        assert [chip.get_attribute("aria-label") for chip in chips.all()] == [
            "Take off: Germany", "Take off: France", "Take off: Munich"]
        page.reload()
        expect(page.get_by_role("heading", name="2 jobs match your search")).to_be_visible()
        on.get_by_role("button", name="Take off: Munich").click()
        expect(page.get_by_role("heading", name="4 jobs match your search")).to_be_visible()
        browser.close()


def test_the_orders_to_sort_by_are_one_list_from_one_left_edge_the_chosen_one_marked(site, capsys):
    """Owner, 2026-11-24, of the filters' "Sort by": "correct the sort by section so it looks structured not
    all over the place". Each order's name and what it goes by started where its button centred it, a
    different edge each. One edge for all three, at a phone's width and a laptop's, the chosen one marked."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 1280, "height": 900}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        page.get_by_role("button", name="Filters").click()
        orders = page.get_by_role("radiogroup", name="Sort by")
        for width in (1280, 390):
            page.set_viewport_size({"width": width, "height": 900})
            edges = orders.locator(".sort-name, .sort-hint").evaluate_all(
                "(all) => [...new Set(all.map((each) => Math.round(each.getBoundingClientRect().left)))]")
            assert len(edges) == 1, f"{width}px: names and hints start at {edges}"
        expect(orders.get_by_role("radio", checked=True)).to_have_count(1)
        orders.get_by_role("radio", name=re.compile("^Newest to your list")).click()
        expect(orders.get_by_role("radio", name=re.compile("^Newest to your list"))).to_be_checked()
        browser.close()


def test_saved_jobs_have_a_search_of_their_own(site, capsys):
    """Owner, 2026-11-24: Bookmarks "should also have a basic search bar and filtering function too". Saved, a
    place of its own in the menu since 2026-12-04."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        for title in TITLES[:2]:
            card = page.locator("article.job-card").filter(
                has=page.get_by_role("button", name=title, exact=True))
            card.get_by_role("button", name="Save for later").click()
            expect(card.get_by_role("button", name="Remove from Saved")).to_be_visible()
        page.locator(".menu").get_by_role("link", name="Saved").click()
        cards = page.locator("article.job-card h3")
        expect(cards).to_have_count(2)

        page.get_by_label("Search saved jobs").fill("senior")
        expect(cards).to_have_text([TITLES[1]])
        page.get_by_label("Search saved jobs").fill("")
        expect(cards).to_have_count(2)
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        browser.close()


def test_applied_shows_a_calendar_of_the_days_applied_and_a_day_tapped_lists_that_days(site, db, capsys):
    """Owner, 2026-11-24: track applications "inside a calendar visually ... where people can see their
    consistent efforts throughout a month via days", opened by "a button called calendar that does a popup
    below the button", and filter them as every list is. Each day says how many were sent that day; a day
    tapped lists that day's alone, said in a chip that takes it off; and how far each got is a filter too."""
    from libs.db.models import User, UserJobState

    base, email, ids = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        for title in TITLES[:2]:
            _mark_applied(page, _card(page, title))
        # Counted beside Applied once the server has both.
        expect(page.locator(".menu .place-count")).to_have_text("2")
        user = db[User.COLLECTION].find_one({"email": email})
        # The second a day and two hours before, in this machine's own time as in the browser's.
        earlier = (datetime.now(UTC) - timedelta(hours=26)).astimezone()
        db[UserJobState.COLLECTION].update_one({"user_id": user["_id"], "job_id": ids[TITLES[1]]},
                                               {"$set": {"applied_at": earlier}})

        page.goto(f"{base}/applied")
        expect(page.get_by_role("heading", name="You applied to 2 jobs")).to_be_visible()
        # A button before the filters, the month opening under it (owner, 2026-11-24): Escape closes it.
        opener = page.get_by_role("button", name="Calendar")
        calendar = page.get_by_role("dialog", name=re.compile("^Your applications in "))
        opener.click()
        expect(calendar).to_be_visible()
        page.keyboard.press("Escape")
        expect(calendar).to_have_count(0)
        expect(opener).to_be_focused()
        opener.click()
        if earlier.month != datetime.now().astimezone().month:
            calendar.get_by_role("button", name="The month before").click()
        said = f"{earlier:%A}, {earlier:%B} {earlier.day}: 1 application"
        calendar.get_by_role("button", name=said).click()
        expect(calendar).to_have_count(0)
        expect(page.get_by_role("heading", name="1 of your 2 applications")).to_be_visible()
        expect(page.locator("article.job-card h3")).to_have_text([TITLES[1]])
        page.get_by_role("group", name="Filters on").get_by_role(
            "button", name=f"Take off: Applied on {earlier:%B} {earlier.day}").click()
        expect(page.get_by_role("heading", name="You applied to 2 jobs")).to_be_visible()

        page.locator("article.job-card").filter(has=page.get_by_role("button", name=TITLES[0], exact=True)) \
            .get_by_role("button", name="I got an interview").click()
        page.get_by_role("button", name="Filters").click()
        page.get_by_role("group", name="Where it stands").get_by_role("button", name="Interview 1").click()
        expect(page.get_by_role("heading", name="1 of your 2 applications")).to_be_visible()
        expect(page.locator("article.job-card h3")).to_have_text([TITLES[0]])
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        browser.close()


def test_my_searchs_suggestions_are_folded_under_their_title_and_one_tapped_is_added(site, db, capsys):
    """Owner, 2026-11-24: "make the suggestions appear in a dropdown, keeping 'Suggested for you — tap one to
    add it' visible but collapsing suggested words under both sections"."""
    from libs.db.models import User

    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        db[User.COLLECTION].update_one({"email": email}, {"$set": {"suggestions": {
            "green": [{"term": "python", "reason": "In your CV"}],
            "red": [{"term": "sales", "reason": "Not in your CV"}], "dismissed": []}}})
        page.goto(f"{base}/words")
        green = page.get_by_text("Suggested for you: tap one to add it")
        red = page.get_by_text("Suggested: tap one to hide those jobs")
        expect(green).to_be_visible()
        # The red words are one line until changed (2026-12-04), their suggestions inside.
        page.locator(".hidden-words").get_by_role("button", name="Change").click()
        expect(red).to_be_visible()
        offered = [page.locator(".suggestion", has_text=word) for word in ("python", "sales")]
        expect(offered[0]).to_be_hidden()
        expect(offered[1]).to_be_hidden()

        green.click()
        offered[0].get_by_role("button", name="+ python").click()
        expect(page.get_by_role("button", name="Remove python")).to_be_visible()
        expect(offered[1]).to_be_hidden()
        browser.close()


def test_a_box_over_the_page_scrolls_between_its_rounded_corners(site, capsys):
    """Owner, 2026-11-18: "the popups have a weird scroll part, because each popup or modal has rounded
    edges". A sheet scrolled whole, so its scrollbar ran down its side and on into its curved corners, and on
    a phone the Filters' foot was wider than the sheet, so it scrolled sideways too. The part that scrolls
    stops a corner's height short of each end its scrollbar runs to (a panel down the right has square
    corners there, a phone's sheet square ones at the foot: 2026-12-04), does not scroll sideways, and the
    round Close is still in its place at the end."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 1280, "height": 560}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        filters = page.get_by_role("dialog", name="Filters")
        for width, height in ((1280, 560), (390, 600)):
            page.set_viewport_size({"width": width, "height": height})
            page.get_by_role("button", name="Filters").click()
            expect(filters).to_be_visible()
            filters.evaluate("(box) => Promise.all(box.getAnimations().map((a) => a.finished))")
            seen = filters.evaluate("""(box) => {
                const scroller = [box, ...box.querySelectorAll("*")].find((e) =>
                  e.scrollHeight > e.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(e).overflowY));
                if (!scroller) return null;
                scroller.scrollTo({top: scroller.scrollHeight, behavior: "instant"});
                const outer = box.getBoundingClientRect(), inner = scroller.getBoundingClientRect();
                const close = box.querySelector(".close").getBoundingClientRect();
                const hit = document.elementFromPoint(close.x + close.width / 2, close.y + close.height / 2);
                const style = getComputedStyle(box);
                return {round: parseFloat(style.borderTopRightRadius),
                        foot: parseFloat(style.borderBottomRightRadius),
                        top: inner.top + scroller.clientTop - outer.top,
                        bottom: outer.bottom - (inner.top + scroller.clientTop + scroller.clientHeight),
                        sideways: scroller.scrollWidth - scroller.clientWidth,
                        close: hit?.closest("button")?.getAttribute("aria-label"),
                        closeSides: [close.width, close.height]};
            }""")
            assert seen, f"{width}px: the Filters do not scroll {height}px tall, so this proves nothing"
            assert seen["top"] >= seen["round"] and seen["bottom"] >= seen["foot"], f"{width}px: {seen}"
            assert seen["sideways"] <= 0, f"{width}px: {seen}"
            assert seen["close"] == "Close", f"{width}px: {seen}"
            # Round: a page's thumb-height rule drew it 36 by 44 on Jobs, round only opened outside a page.
            assert seen["closeSides"][0] == seen["closeSides"][1], f"{width}px: {seen}"
            filters.get_by_role("button", name="Close").click()
            expect(filters).to_have_count(0)
        browser.close()


def test_the_match_score_filter_is_a_row_of_numbers_that_keeps_the_jobs_scored_that_or_more(site, db, capsys):
    """Owner, 2026-11-16: a filter of its own, numbers rather than words, "for a score or above it". Each
    card's badge says its score out of 10; a number picked leaves the jobs whose badge shows it or more, and
    "Any" brings the rest back."""
    from time import monotonic

    from libs import fit
    from libs.db import insert, now
    from libs.db.models import CorpusJob

    base, email, _ = site
    # Their words are in it, so it is on their list, but it is not their job.
    insert(db, CorpusJob(
        url="https://jobs.example.com/sales", source="test", title="Sales Development Representative",
        company="Acme", location="Berlin, Germany", country="DE", city="Berlin", is_remote=True,
        language="en", first_seen_at=now(), described_at=now(),
        description="Book meetings for our backend engineer recruiting platform: outbound calls, Salesforce, "
                    "a target every quarter."))
    fit.catch_up(db, deadline=monotonic() + 30)  # what the harvest gives a posting with its text
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        badges = page.locator("article.job-card .tag.match")
        expect(badges).to_have_count(3)
        shown = [int(text.split()[1].split("/")[0]) for text in badges.all_inner_texts()]
        page.get_by_role("button", name="Filters").click()
        filters = page.get_by_role("dialog", name="Filters")
        steps = filters.get_by_role("group", name="Match score")
        expect(steps.get_by_role("button")).to_have_text(["Any", "5+", "6+", "7+", "8+", "9+"])

        at = max(5, min(9, max(shown)))
        kept = [score for score in shown if score >= at]
        assert 0 < len(kept) < len(shown), f"a number that leaves some out: {shown}"
        steps.get_by_role("button", name=f"Match score {at} or more").click()
        expect(badges).to_have_count(len(kept))
        assert all(int(text.split()[1].split("/")[0]) >= at for text in badges.all_inner_texts())
        expect(steps.get_by_role("button", name=f"Match score {at} or more")).to_have_attribute(
            "aria-pressed", "true")
        steps.get_by_role("button", name="Any match score").click()
        expect(badges).to_have_count(3)
        # Picked and the filters closed, it is a chip under the search, which takes it off again.
        steps.get_by_role("button", name=f"Match score {at} or more").click()
        filters.get_by_role("button", name="Close").click()
        expect(badges).to_have_count(len(kept))
        on = page.get_by_role("group", name="Filters on")
        on.get_by_role("button", name=f"Take off: Match {at}+").click()
        expect(badges).to_have_count(3)
        browser.close()


def test_each_plan_sees_the_two_it_is_not_on_and_moves_to_either(site, capsys, monkeypatch):
    """Owner, 2026-12-11: one page for every plan, "they're always going to have two options to upgrade
    or downgrade". Each shows the two plans it is not on, with their prices and what each adds to Free,
    ticked or locked. From Free, Stripe's form for the plan picked; from a plan that pays, Stripe's confirm
    screen for that switch or for the cancel. Stripe is not set up here, so the server is given the prices
    Stripe would answer, and the test stands in for the address of Stripe's screen. The page lists what the
    membership adds to Free, never Starter's wait beside its own (owner, 2026-11-22: "i get jobs 3 days after
    they are posted which is not true but it appears")."""
    from libs.db import database
    from services.api import billing_routes
    from services.api.billing_routes import Plan

    base, email, _ = site
    # As Stripe would answer: the membership with its 7 free days, Starter with none (owner, 2026-11-17).
    month = {"currency": "gbp", "interval": "month", "interval_count": 1}
    prices = {"member": Plan(amount=499, trial_days=7, **month),
              "starter": Plan(amount=299, trial_days=0, **month)}
    monkeypatch.setattr(billing_routes, "plan", lambda db, which="member": prices[which])
    monkeypatch.setattr(billing_routes, "priced", lambda price, trial=0: prices.get(price))

    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys, member=False)
        _onboard(page)
        page.goto(f"{base}/#/upgrade")
        plans = page.get_by_role("group", name="Plan")
        member, starter = (plans.get_by_role("button", name=re.compile(f"^{name}"))
                           for name in ("Member", "Starter"))
        gains, lit, locked = (page.locator(f".gains li{which}") for which in ("", ".on", ":not(.on)"))
        # They came for the membership (owner, 2026-12-11: "the user already clicked upgrade to member"):
        # picked for them, its price with its free days, Starter's with none, everything it adds to Free
        # ticked, and Stripe's form under it, nothing to tap first.
        expect(page.get_by_role("heading", name="Become a member")).to_be_visible()
        expect(plans.get_by_role("button")).to_have_count(2)
        expect(member).to_have_attribute("aria-pressed", "true")
        expect(member).to_contain_text("£4.99")
        expect(member).to_contain_text("7 days free")
        expect(starter).to_contain_text("£2.99")
        expect(starter).not_to_contain_text("days free")
        expect(gains).to_have_count(7)
        expect(locked).to_have_count(0)
        expect(page.locator(".upgrade-pay")).to_be_visible()

        # Starter picked: its share of new jobs, as Admin sets it, where the membership's every one was, what
        # it adds ticked (notifications, a cover letter), and what only the membership has locked in its place
        # (the match score with its filter, a CV, adding a job, the ATS check).
        starter.click()
        expect(starter).to_have_attribute("aria-pressed", "true")
        expect(gains.first).to_contain_text("1 in 2")
        expect(lit).to_have_count(3)
        expect(locked).to_have_count(4)

        database().users.update_one({"email": email}, {"$set": {
            "subscription_status": "active", "subscription_plan": "starter", "subscription_price": "starter",
            "period_ends_at": datetime(2027, 1, 17, 12, tzinfo=UTC)}})
        _moving_from_starter(page, base)
        page.goto(f"{base}/jobs")
        _the_way_up(page, base)

        database().users.update_one({"email": email}, {"$set": {
            "subscription_plan": "member", "subscription_price": "member"}})
        _moving_from_member(page, base)
        database().users.update_one({"email": email}, {"$set": {"subscription_next_price": "starter"}})
        _staying_a_member(page, base)
        browser.close()


def _stripes_screen(page, base: str, flow: str) -> None:
    """Stripe's confirm screen for `flow`, stood in for by an address of the site's own: the page asks for it
    and goes there."""
    page.route(re.compile(rf"/billing/portal\?flow={flow}$"),
               lambda route: route.fulfill(json={"url": f"{base}/settings?{flow}"}))


def _moving_from_starter(page, base: str) -> None:
    """On Starter: Free and the membership, the membership picked, everything it adds ticked and its
    button Stripe's screen for the switch; Free picked locks it all, and its button is Stripe's screen for
    the cancel."""
    page.reload()
    plans = page.get_by_role("group", name="Plan")
    gains = page.locator(".gains li")
    expect(page.get_by_role("heading", name="Move up to Member")).to_be_visible()
    expect(plans.get_by_role("button")).to_have_text([re.compile("^Free"), re.compile("^Member")])
    expect(plans.get_by_role("button", name=re.compile("^Member"))).to_have_attribute("aria-pressed", "true")
    expect(gains.and_(page.locator(".on"))).to_have_count(7)
    expect(page.get_by_role("button", name="Switch to Member")).to_be_enabled()
    # What it costs today is said before the tap (owner, 2026-12-17: the whole price, "straight away").
    expect(page.locator(".upgrade-when")).to_contain_text("£4.99")
    plans.get_by_role("button", name=re.compile("^Free")).click()
    expect(page.locator(".upgrade-when")).to_contain_text("17")
    expect(gains.and_(page.locator(".on"))).to_have_count(0)
    _stripes_screen(page, base, "cancel")
    page.get_by_role("button", name="Cancel membership").click()
    expect(page).to_have_url(f"{base}/settings?cancel")
    # Cancelling is in plain sight in Settings too (owner, 2026-12-11).
    expect(page.get_by_role("button", name="Cancel membership")).to_be_visible()


def _moving_from_member(page, base: str) -> None:
    """A member: Free and Starter, neither picked, and everything ticked; Starter picked, its button is
    Stripe's screen for the switch down."""
    page.goto(f"{base}/#/upgrade")
    plans = page.get_by_role("group", name="Plan")
    expect(page.get_by_role("heading", name="You're a member")).to_be_visible()
    expect(plans.get_by_role("button")).to_have_text([re.compile("^Free"), re.compile("^Starter")])
    expect(plans.locator("[aria-pressed=true]")).to_have_count(0)
    expect(page.locator(".gains li.on")).to_have_count(7)
    # Nothing to do until a plan is picked.
    expect(page.locator(".upgrade-pick button:not(.plan-switch button)")).to_have_count(0)
    plans.get_by_role("button", name=re.compile("^Starter")).click()
    # The day it happens and what is paid from then on, not a charge today.
    expect(page.locator(".upgrade-when")).to_contain_text("17")
    expect(page.locator(".upgrade-when")).to_contain_text("£2.99")
    _stripes_screen(page, base, "starter")
    page.get_by_role("button", name="Switch to Starter").click()
    expect(page).to_have_url(f"{base}/settings?starter")


def _staying_a_member(page, base: str) -> None:
    """A member whose switch to Starter waits for the end of the month: told so, and one tap calls it off."""
    page.goto(f"{base}/#/upgrade")
    expect(page.locator(".upgrade-lede")).to_contain_text("£2.99")
    stay = page.get_by_role("button", name="Stay on Member")
    page.route("**/billing/stay", lambda route: route.fulfill(json={}))
    with page.expect_request("**/billing/stay"):
        stay.click()


def _the_way_up(page, base: str) -> None:
    """For a plan that waits, one reminder on a page, at the head of their jobs and only there (owner,
    2026-12-11: on every page it "can become annoying"): how many of the last day's jobs a member sees now and
    they do not (the two jobs the site found today; owner, 2026-12-22: "a 24h mark"), the way to the plans.
    Their other pages ask nothing; the menu's own way up is the menu's."""
    waiting = page.locator(".page-head").get_by_role("link", name="2 new jobs in the last 24 hours")
    expect(waiting).to_have_attribute("href", "/upgrade")
    page.goto(f"{base}/#/bookmarks")
    expect(page.locator("main h1")).to_be_visible()
    expect(page.locator('main a[href="/upgrade"]')).to_have_count(0)
    page.goto(f"{base}/jobs")


def test_the_buttons_of_jobs_side_by_side_sit_along_one_line(site, capsys):
    """Two columns on a laptop, each card as tall as the tallest in its row: its buttons sit at its bottom,
    so a row reads straight across however much each card says (owner, 2026-11-22: "larger containers with
    jobs might be bigger and in terms of design it looks weird"). The first card is given a title over several
    lines here, and the second card's buttons go down with it."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 1280, "height": 900}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        cards = page.locator(".jobs > article.job-card")
        expect(cards).to_have_count(2)
        before = cards.nth(1).locator(".job-bar").bounding_box()
        cards.first.locator("h3 .title").evaluate(
            "(title) => { title.textContent += ', ' + 'with a far longer title than the other '.repeat(6); }")
        long, short = (cards.nth(index).bounding_box() for index in (0, 1))
        assert abs(long["y"] - short["y"]) < 1, "one row"
        assert abs(long["height"] - short["height"]) < 1, "as tall as each other"
        tops = [cards.nth(index).locator(".job-bar").bounding_box()["y"] for index in (0, 1)]
        assert abs(tops[0] - tops[1]) < 1, "along one line, not under the shorter card's text"
        assert cards.nth(1).locator(".job-bar").bounding_box()["y"] > before["y"] + 40, "down with the row"
        browser.close()


def test_a_job_opens_whole_and_skipping_survives_a_lost_connection_and_new_jobs_wait_for_a_tap(site, capsys):
    """The company and the country stand out, and how long ago a job was found keeps moving on a page
    left open; a tap on a job shows all of it, and its × or a tap outside closes it, with a CV made
    inside it ready on the card; a Skip made offline is sent when the connection is back and holds
    after a refresh; a job found meanwhile is counted, not pushed into the list, until it is asked
    for (owner, 2026-11-02)."""
    from libs.db import database

    base, email, ids = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 1280, "height": 860}).new_page()
        page.clock.install()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        cards = page.locator("article.job-card")

        def card(title):
            return cards.filter(has=page.get_by_role("button", name=title, exact=True))

        _where_and_when(page, card(TITLES[0]))

        view = page.get_by_role("dialog", name=TITLES[0])
        card(TITLES[0]).locator(".why").click()
        expect(view.locator(".description")).to_contain_text("Python, Postgres")
        view.get_by_role("button", name="Close").click()
        expect(view).to_have_count(0)
        card(TITLES[0]).get_by_role("button", name=TITLES[0]).click()
        expect(view).to_be_visible()
        page.mouse.click(5, 5)
        expect(view).to_have_count(0)

        card(TITLES[0]).get_by_role("button", name=TITLES[0]).click()
        expect(view).to_be_visible()
        _asked_over_the_open_job(page, view)
        view.get_by_role("button", name="Close").click()
        _closes_for_good(page, card(TITLES[0]), view)

        page.context.set_offline(True)
        card(TITLES[1]).get_by_role("button", name="Skip").click()
        expect(card(TITLES[1])).to_have_count(0)
        page.context.set_offline(False)
        state = database().user_job_state
        for _ in range(100):
            if state.count_documents({"job_id": ids[TITLES[1]], "dismissed_at": {"$ne": None}}):
                break
            time.sleep(0.1)
        else:
            pytest.fail("the Skip made offline never reached the server")
        page.reload()
        expect(page.get_by_role("heading", name="1 job matches your keywords")).to_be_visible()
        expect(card(TITLES[1])).to_have_count(0)
        # Drawn at once from what this device kept, and read again: a job added before that answer is in it,
        # not one that came since (a run under load, 2026-12-16).
        expect(page.locator(".jobs[aria-busy]")).to_have_count(0)

        # One arrives as one leaves, past its shelf life: the button counts the one that came, and not the one
        # that went (owner, 2026-12-05), and the list it brings is the one with it.
        _jobs(database(), "later", ["Backend Engineer Late"])
        database().corpus.update_one({"_id": ids[TITLES[0]]},
                                     {"$set": {"first_seen_at": datetime.now(UTC) - timedelta(days=30)}})
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        expect(cards).to_have_count(1)
        page.get_by_role("button", name="1 new job · Show it", exact=True).click()
        expect(card("Backend Engineer Late").get_by_text("New", exact=True)).to_be_visible()
        expect(page.get_by_role("heading", name="1 job matches your keywords")).to_be_visible()
        browser.close()


def test_my_search_keeps_itself_and_applied_opens_the_whole_job(site, capsys):
    """My search keeps itself (2026-12-04): a country typed in is saved with no button, and one taken off a
    moment before leaving is kept on the way out, where until then the page asked "Save your changes?". Each
    green word says how many jobs on their list have it, and the red words are one line until changed. A job
    applied to opens whole from Applied too, an uploaded CV is plainly not the place to upload one, and the
    CVs made are folded, found by a search and the old ones deleted (owner, 2026-11-02)."""
    from libs.db import database

    base, email, ids = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 1280, "height": 860}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        tabs = page.locator(".menu .place")

        tabs.filter(has_text="My search").click()
        # Both jobs have "backend engineer"; "golang", added in setting up, is on none, and says no number.
        expect(page.locator(".word.green", has_text="backend engineer")).to_have_text(
            re.compile("backend engineer · 2"))
        expect(page.locator(".word.green", has_text="golang")).not_to_have_text(re.compile("·"))
        # The red words, one line until somebody changes them.
        expect(page.get_by_label("Add to: Keywords I don't want")).to_have_count(0)
        page.locator(".hidden-words").get_by_role("button", name="Change").click()
        expect(page.get_by_label("Add to: Keywords I don't want")).to_be_visible()

        user = database().users.find_one({"email": email})

        def countries() -> list[str]:
            config = database().user_config.find_one({"user_id": user["_id"]})["config"]
            return config["sections"][0]["locations"]

        def saving():
            return page.expect_response(lambda answer: answer.url.endswith("/onboarding/config")
                                        and answer.request.method == "PUT")

        with saving():
            page.get_by_label("Add to: Countries").fill("Austria")
            page.get_by_label("Add to: Countries").press("Enter")
        assert "austria" in countries(), "kept with no button"

        page.get_by_role("button", name="Remove Austria").click()
        with saving():
            tabs.filter(has_text="Applied").click()
        expect(page.get_by_role("heading", name=re.compile("You applied to"))).to_be_visible()
        assert "austria" not in countries(), "kept on the way out"
        tabs.filter(has_text="Jobs").click()

        card = page.locator("article.job-card").filter(
            has=page.get_by_role("button", name=TITLES[0], exact=True))
        _mark_applied(page, card)
        expect(page.get_by_text(f"Applied: {TITLES[0]}")).to_be_visible()
        tabs.filter(has_text="Applied").click()
        page.get_by_role("button", name=TITLES[0], exact=True).click()
        view = page.get_by_role("dialog", name=TITLES[0])
        expect(view.locator(".description")).to_contain_text("Python, Postgres")
        view.get_by_role("button", name="Close").click()
        _how_far_it_got(page)

        tabs.filter(has_text="My documents").click()
        _switched_off_and_on(page, user["_id"])
        expect(page.locator("label.drop.quiet", has_text="Upload a file")).to_be_visible()
        _made_documents(page, user["_id"], ids[TITLES[0]])
        tabs.filter(has_text="My search").click()
        _refuses_a_keyword_it_could_not_keep(page, user["_id"])
        _asks_before_leaving_what_it_cannot_keep(page, user["_id"])
        _keeps_one_on(page)
        browser.close()


def _refuses_a_keyword_it_could_not_keep(page, user_id) -> None:
    """A keyword the server would not keep, one letter here (2026-12-10, "keywords cannot be added to or taken
    away"), is refused at the box with the reason, and is not left on the page to have every change after it
    refused too: the next keyword is kept."""
    from libs.db import database

    box = page.get_by_label(f"Add to: {WANT}")
    box.fill("C")
    box.press("Enter")
    expect(page.locator(".word.green", has_text=re.compile(r"^C\b"))).to_have_count(0)
    expect(page.locator(".field").filter(has=box).get_by_role("alert")).to_be_visible()
    with page.expect_response(lambda answer: answer.url.endswith("/onboarding/config")
                              and answer.request.method == "PUT") as answer:
        box.fill("kotlin")
        page.get_by_role("button", name="+ Add").first.click()
    assert answer.value.ok
    config = database().user_config.find_one({"user_id": user_id})["config"]
    assert "kotlin" in config["sections"][0]["keywords"]


def _asks_before_leaving_what_it_cannot_keep(page, user_id) -> None:
    """Any keyword can be taken off, but a search is kept only with three (owner, 2026-12-10: people left it
    below three thinking it was saved): leaving then asks first, by the browser's Back or a link of the site,
    and leaving goes back to the search as it was last kept, the keywords they don't want too."""
    from libs.db import database

    def kept() -> dict:
        return database().user_config.find_one({"user_id": user_id})["config"]["sections"][0]

    before = kept()
    greens = page.locator(".word.green")
    expect(greens).to_have_count(len(before["keywords"]))
    for _ in range(len(before["keywords"])):
        greens.first.get_by_role("button").click()
    expect(greens).to_have_count(0)
    page.locator(".hidden-words").get_by_role("button", name="Change").click()
    page.get_by_label("Add to: Keywords I don't want").fill("recruiter")
    page.get_by_label("Add to: Keywords I don't want").press("Enter")

    question = page.get_by_role("dialog", name="Leave without saving?")
    page.go_back()
    expect(question).to_be_visible()
    expect(page).to_have_url(re.compile(r"/words$"))
    question.get_by_role("button", name="No, stay").click()
    expect(question).to_have_count(0)
    expect(greens).to_have_count(0)

    page.locator(".menu .place").filter(has_text="Jobs").click()
    expect(question).to_be_visible()
    question.get_by_role("button", name="Yes, leave").click()
    expect(page).to_have_url(re.compile(r"/jobs$"))
    assert kept() == before, "nothing kept below three keywords"
    page.locator(".menu .place").filter(has_text="My search").click()
    expect(greens).to_have_count(len(before["keywords"]))
    page.locator(".hidden-words").get_by_role("button", name="Change").click()
    expect(page.locator(".word.red", has_text="recruiter")).to_have_count(0)


def _keeps_one_on(page) -> None:
    """How they work and the job type always keep one on (owner, 2026-12-10): the last one on cannot be
    switched off, here or in setting up, which is the same form."""
    groups = page.locator("fieldset.picker")
    expect(groups).to_have_count(2)
    for group in groups.all():
        switches = group.get_by_role("switch")
        switches.first.set_checked(True)
        for each in switches.all()[1:]:
            each.set_checked(False)
        expect(switches.first).to_be_checked()
        expect(switches.first).to_be_disabled()


def _add_key(accounts, name: str, key: str) -> None:
    """An API key, through the fold-out beneath the sign-ins."""
    accounts.get_by_text("Use an API key instead").click()
    accounts.get_by_label("Which key").select_option(label=name)
    accounts.get_by_role("textbox", name=re.compile(f"^{name}")).fill(key)
    accounts.get_by_role("button", name="Add this key").click()
    expect(accounts.get_by_role("switch", name=f"Use {name}")).to_be_checked()


def _switched_off_and_on(page, user_id) -> None:
    """An uploaded CV is in use; switched off it stays listed and says it is not used, in the
    database too; switched on again, it is in use."""
    from libs.db import database

    uploaded = page.get_by_role("list", name="Uploaded")
    expect(uploaded.get_by_text("cv.txt")).to_be_visible()
    expect(uploaded.get_by_text("In use")).to_be_visible()
    uploaded.get_by_role("switch", name="Use cv.txt").click()
    expect(uploaded.get_by_text("Not used")).to_be_visible()
    assert database().user_documents.find_one({"user_id": user_id})["in_use"] is False
    uploaded.get_by_role("switch", name="Use cv.txt").click()
    expect(uploaded.get_by_text("In use")).to_be_visible()
    # And downloaded again, as it was uploaded (owner, 2026-11-10).
    with page.expect_download() as downloaded:
        uploaded.get_by_role("link", name="Download cv.txt").click()
    assert downloaded.value.suggested_filename == "cv.txt"
    assert pathlib.Path(downloaded.value.path()).read_bytes() == CV.encode()


def _where_and_when(page, card) -> None:
    """The company and the country stand out, and a page left open keeps its times right: two hours
    on, the card says so with no refresh (five minutes past the hour: the clock reads to the minute)."""
    expect(card.locator(".company")).to_have_text("Acme")
    expect(card.locator(".country")).to_have_text("Germany")
    expect(card.locator(".job-meta").first).to_contain_text("Berlin · Remote · Found")
    page.clock.fast_forward("02:05:00")
    expect(card.locator(".job-meta").first).to_contain_text("Found 2h ago")


def _how_far_it_got(page) -> None:
    """On Applied, each job says how far it got (owner, 2026-11-03), and moves on by its track (owner,
    2026-12-05): the next step tapped when it happens, the end when it stopped, the steps lit as far as it
    went, and Undo for a mistaken tap. Taken off from the job opened, and only once they say so."""
    card = page.locator("article.job-card").first
    steps = card.get_by_role("list", name="Where this application stands")
    expect(steps.locator("li.done")).to_have_text(["Applied"])

    card.get_by_role("button", name="I got an interview").click()
    expect(steps.locator("li.done")).to_have_text(["Applied", "Interview"])
    card.get_by_role("button", name="Not this time").click()
    expect(steps.locator("li.done")).to_have_text(["Applied", "Interview", "Ended"])
    expect(card.get_by_role("button", name="I got an offer")).to_have_count(0)

    card.get_by_role("button", name="Undo").click()
    expect(card.get_by_role("button", name="I got an offer")).to_be_visible()
    page.reload()  # and it is kept on the server
    expect(steps.locator("li.done")).to_have_text(["Applied", "Interview"])
    expect(card.get_by_role("button", name="I did not apply")).to_have_count(0)

    # Taken off Applied only once they say so (owner, 2026-11-16), and then back among their jobs.
    title = card.locator("h3").inner_text()
    card.get_by_role("button", name=title, exact=True).click()
    view = page.get_by_role("dialog", name=title)
    asked = page.get_by_role("dialog", name="Take this off Applied?")
    view.get_by_role("button", name="I did not apply").click()
    asked.get_by_role("button", name="Keep it").click()
    expect(asked).to_have_count(0)
    expect(steps.locator("li.done")).to_have_text(["Applied", "Interview"])
    view.get_by_role("button", name="I did not apply").click()
    asked.get_by_role("button", name="Take it off").click()
    expect(page.get_by_role("heading", name="You applied to 0 jobs")).to_be_visible()
    page.locator(".menu .place").filter(has_text="Jobs").click()
    expect(page.get_by_role("button", name=title, exact=True)).to_be_visible()


def _made_documents(page, user_id, job_id: int) -> None:
    """Six kept, the CV made 40 days ago: the newest five in sight and the rest asked for (owner,
    2026-12-09: "more visible so they can find the actual cv via search"), found by a search, the old one
    picked out by its age and deleted while the new ones stay, and one deleted by its own bin once that is
    answered."""
    from libs.db import database, insert, now
    from libs.db.models import BuiltDocument

    for number, minutes in enumerate((40 * 24 * 60, 5, 4, 3, 2, 1), start=900_001):
        insert(database(), BuiltDocument(id=number, user_id=user_id, job_id=job_id, mode="instant",
                                         kind="cover" if minutes < 60 else "cv", filename="made.pdf",
                                         content=b"%PDF-", size=5, saved=True,
                                         created_at=now() - timedelta(minutes=minutes)))
    kept = database().built_documents
    page.reload()
    made = page.locator(".made-list li")
    expect(made).to_have_count(5)
    page.get_by_label("Search your documents").fill("no such job")
    expect(made).to_have_count(0)
    page.get_by_label("Search your documents").fill(TITLES[0][:7])
    expect(made).to_have_count(6)
    page.get_by_label("Made", exact=True).select_option(label="Made over a month ago")
    expect(made).to_have_count(1)
    page.get_by_role("button", name="Delete this one").click()
    page.get_by_role("dialog", name="Delete this one?").get_by_role("button", name="Delete").click()
    # Five are left, too few for a search of their own: it stays while it is narrowing them, to be cleared.
    expect(made).to_have_count(0)
    page.get_by_label("Made", exact=True).select_option(label="Made any time")
    expect(made).to_have_count(5)
    assert kept.count_documents({"user_id": user_id, "kind": "cv"}) == 0, "the old one went"

    made.first.get_by_role("button", name=re.compile("^Delete ")).click()
    asked = page.get_by_role("dialog", name="Delete this one?")
    asked.get_by_role("button", name="Keep").click()
    assert kept.count_documents({"user_id": user_id}) == 5, "a bin deletes nothing until it is answered"
    made.first.get_by_role("button", name=re.compile("^Delete ")).click()
    asked.get_by_role("button", name="Delete").click()
    expect(made).to_have_count(4)
    assert kept.count_documents({"user_id": user_id}) == 4


def test_telegram_is_three_steps_with_no_chat_id_and_the_daily_email_one_switch(site, db, capsys,
                                                                                 monkeypatch):
    """Their own bot, set up inside the alert that sends to Telegram (owner, 2026-11-19): paste its token,
    press Start in it, and the form says it is connected by itself; until then the alert's card says Telegram
    is not connected, with the button that connects it. Reached from the offer at the top of the jobs once
    setting up is done (2026-12-04; it was setting up's last screen). Telegram's Bot API is the stand-in from
    the alerts tests; everything else is the real site. The daily email is everybody's (owner, 2026-12-22): on
    from the start, one switch in Settings, and one button on the page its email's link opens."""
    from libs import telegram as bot_api
    from libs.secrets import generate_key
    from tests.test_alerts import FakeTelegram

    monkeypatch.setenv("SECRETS_KEK", f"k1:{generate_key()}")
    fake = FakeTelegram()
    monkeypatch.setattr(bot_api.httpx, "post", fake.post)
    token = fake.make_bot("alice_jobs_bot")
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        offer = page.get_by_role("region", name="Get notified")
        offer.get_by_role("button", name="Set up notifications").click()
        expect(page.get_by_role("heading", name="Notifications", exact=True)).to_be_visible()

        # My search sends to Telegram from the start, and its card says Telegram is not set up.
        mine = _alert_card(page, "My search")
        unset = "Telegram is not connected yet."
        expect(mine).to_contain_text(unset)
        expect(page.get_by_role("button", name="Pause alerts")).to_have_count(0)
        mine.get_by_role("button", name="Connect Telegram").click()
        form = page.get_by_role("dialog", name="Change “My search”")
        expect(form.get_by_text("Make your bot.")).to_be_visible()
        # Enter in the token box saves the token, not the alert around it.
        form.get_by_label("Bot token").fill(token)
        form.get_by_label("Bot token").press("Enter")
        expect(form.get_by_text("Saved: @alice_jobs_bot.")).to_be_visible()
        expect(form.get_by_role("link", name="Open @alice_jobs_bot")).to_have_attribute(
            "href", "https://t.me/alice_jobs_bot")
        expect(form.get_by_text("Waiting for you to press Start…")).to_be_visible()

        fake.press_start(token)
        expect(form.get_by_text(
            "Connected to @alice_jobs_bot. Every notification that sends to Telegram uses it.")
               ).to_be_visible(timeout=10_000)
        form.get_by_role("button", name="Send a test").click()
        expect(form.get_by_text("Sent. Check Telegram.")).to_be_visible()
        assert [chat for _, chat, _ in fake.sent] == ["4242", "4242"], "the welcome, then the test"
        # Unticked, Telegram's setup goes; ticked again, it says where it stands.
        form.get_by_label("Telegram").uncheck()
        expect(form.get_by_text("Connected to @alice_jobs_bot.", exact=False)).to_have_count(0)
        form.get_by_label("Telegram").check()
        expect(form.get_by_role("button", name="Disconnect")).to_be_visible()

        form.get_by_role("button", name="Save", exact=True).click()
        expect(mine).to_contain_text("Telegram")
        expect(mine).not_to_contain_text(unset)

        monkeypatch.setenv("PUBLIC_URL", base)
        _the_daily_email_is_one_switch(page, base, db.users.find_one({"email": email})["_id"])
        browser.close()


def _the_daily_email_is_one_switch(page, base: str, user_id) -> None:
    """On from the start and switched in Settings; and the link in the email, opened, takes them off the list
    in one tap, which Settings then says."""
    from libs.mail.unsubscribe import page_link

    page.goto(f"{base}/settings")
    daily = page.get_by_role("switch", name="Email me new jobs each morning")
    expect(daily).to_be_checked()
    # Turned when the server says so, as the photo's switch is: clicked, then waited for.
    daily.click()
    expect(daily).not_to_be_checked()
    expect(daily).to_be_enabled()
    page.reload()
    expect(daily).not_to_be_checked()
    daily.click()
    expect(daily).to_be_checked()
    expect(daily).to_be_enabled()
    page.goto(page_link(user_id))
    page.get_by_role("button", name="Stop the emails").click()
    expect(page.get_by_role("link", name="Open Settings")).to_be_visible()
    page.goto(f"{base}/settings")
    expect(daily).not_to_be_checked()


def _emailed(capsys, route: str) -> str:
    """The link in the email just printed. The email goes after the page has its answer, so it may be
    a moment behind the screen that says it was sent."""
    printed = ""
    for _ in range(50):
        printed += capsys.readouterr().out
        if found := re.search(rf"http://\S+/{route}#token=\S+", printed):
            return found.group(0)
        time.sleep(0.1)
    pytest.fail(f"no {route} link was emailed")


PASSWORD = "correct-horse-battery-9"


def _fill_sign_up(page, email: str, password: str = PASSWORD) -> None:
    """The sign-up form as a person fills it: the password twice, and the box ticked that agrees to the Terms,
    naming the limits on our liability, with the policies beside them; without it there is no account (owner,
    2026-11-12)."""
    page.get_by_label("Email").fill(email)
    page.get_by_label(re.compile(r"^Password")).fill(password)
    page.get_by_label("Confirm password").fill(password)
    page.get_by_label(re.compile(r"^I agree to the Terms, including the limits on our liability")).check()
    page.get_by_role("button", name="Create account").click()
    expect(page.get_by_role("heading", name="Check your email")).to_be_visible()


def _sign_up(page, base: str, email: str, capsys, *, member: bool = True) -> None:
    """Sign up, open the link from the email, which is printed rather than sent, pick the free plan on the
    page between it and setting up, and land on setting up's first step. `member`: with a membership begun,
    as Stripe's webhook writes one."""
    page.goto(f"{base}/#/signup")
    _fill_sign_up(page, email)
    page.goto(_emailed(capsys, "verify"))
    _pick_free(page)
    if member:
        _member(page, email)


def _pick_free(page) -> None:
    """The page between the email link and setting up: the free plan, and on to setting up."""
    expect(page.get_by_role("heading", name="Choose your plan")).to_be_visible()
    page.get_by_role("button", name="Start free").click()
    expect(page.locator("label.drop", has_text="Upload your CV")).to_be_visible()



def _member(page, email: str) -> None:
    """Stripe's part: a trial begun, as its webhook writes it; the page read again."""
    from libs.db import database
    from libs.db.models import User

    database()[User.COLLECTION].update_one({"email": email}, {"$set": {"subscription_status": "trialing"}})
    page.reload()


def test_a_free_account_sees_each_job_a_week_late_and_the_way_to_a_membership_where_it_is_missed(
        site, db, capsys, monkeypatch):
    """Owner, 2026-11-12: a free account, with no card asked, sees the jobs a week after members do; the
    documents and the alerts are a member's, and each place they are missed says so with the way to the
    membership. Their share of the new jobs is theirs at once (2026-12-23), under "Posted" as it opens for
    everybody, on the last 24 hours (2026-12-24)."""
    from libs.db import insert, now
    from libs.db.models import CorpusJob
    from services.api import billing_routes

    base, email, _ = site
    monkeypatch.setattr(billing_routes, "plan", lambda db, which="member": billing_routes.Plan(
        amount=499, currency="gbp", interval="month", interval_count=1, trial_days=7)
        if which == "member" else None)
    # One found a week ago, and one today whose number is in Free's share: the site's own three have none.
    for title, found, lot in (("Backend Engineer, a week ago", now() - timedelta(days=8), None),
                              ("Backend Engineer, one in five", now(), 0.1)):
        insert(db, CorpusJob(url=f"https://jobs.example.com/{uuid.uuid4()}", source="test", company="Acme",
                             title=title, location="Berlin, Germany", country="DE", language="en",
                             first_seen_at=found, described_at=found, lot=lot,
                             description="Backend Engineer. Python, Postgres."))
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys, member=False)
        _onboard(page)

        # The last 24 hours: the job of their share, and not the three others found today. Any time: the
        # week-old job with it.
        expect(page.get_by_role("heading", name="1 job matches your keywords")).to_be_visible()
        _the_way_up(page, base)
        posted, cards = page.get_by_label("Posted"), page.locator("article.job-card")
        expect(posted).to_have_value("24")
        posted.select_option("")
        expect(cards).to_have_count(2)
        posted.select_option("24")
        expect(cards).to_have_count(1)
        _what_their_plan_lacks_is_locked(page)
        _applying(page, page.locator("article.job-card").first)
        # Their plan makes no documents: the button is locked, and tapped, the pop-up and its way up.
        page.get_by_role("button", name="Make my CV").click()
        locked = page.get_by_role("dialog", name="A CV for each job")
        locked.get_by_role("link", name="Try 7 days free").click()
        expect(page.get_by_role("heading", name="Become a member")).to_be_visible()
        expect(page.get_by_text("Payments aren't set up yet.")).to_be_visible()
        # How many of their jobs a member sees now, and the way to pay in sight on a phone without a scroll
        # (owner, 2026-12-11: "the option to upgrade should be instantly there").
        expect(page.locator(".upgrade-lede .waiting")).to_have_text("2 new jobs in the last 24 hours")
        expect(page.locator(".upgrade-pay")).to_be_in_viewport()
        # The way back at the top, to the page they came from (owner, 2026-11-12), not a link at the foot.
        page.get_by_role("button", name="← Back").click()
        expect(page.get_by_role("heading", name="1 job matches your keywords")).to_be_visible()

        page.goto(f"{base}/#/documents")
        documents = "Cover letters for each job come with Starter, and CVs with the membership."
        expect(page.get_by_text(documents)).to_be_visible()
        page.goto(f"{base}/#/alerts")
        expect(page.get_by_text("Notifications come with Starter and the membership.")).to_be_visible()
        # And so does bringing a job in by its link (owner, 2026-11-16): the tab says so, with the way there.
        page.goto(f"{base}/#/add")
        expect(page.get_by_text("Adding a job by its link comes with a membership.")).to_be_visible()
        expect(page.get_by_label("The job's link")).to_have_count(0)
        page.goto(f"{base}/#/settings")
        expect(page.get_by_text("The free plan.")).to_be_visible()

        browser.close()


def test_the_plan_is_picked_after_the_email_link_on_the_landing_pages_cards(site, capsys, monkeypatch):
    """Owner, 2026-11-12: signing up asks for no plan; after the email link and before setting up, the
    landing page's two cards, and nothing past them by the address alone. The landing page's Member card
    opens that page on Stripe's checkout, its price large over it, which says plainly here, where Stripe has
    no keys, that payments aren't set up; the way back is to the cards, not past them."""
    from libs.membership import trial_days
    from services.api import billing_routes

    base, email, _ = site
    # Both paid plans have a price at Stripe: 4.99 and 2.99, shown as reduced from the operator's 29.99 and
    # 18.99 with the saving worked out (owner, 2026-11-16); each with its own free days, by the site's rule:
    # the membership's, and none on Starter (owner, 2026-11-17).
    monkeypatch.setattr(billing_routes, "plan", lambda db, which="member": billing_routes.Plan(
        amount={"member": 499, "starter": 299}[which], currency="gbp", interval="month", interval_count=1,
        trial_days=trial_days(db, which)))
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        page.goto(f"{base}/#/signup")
        expect(page.get_by_text("Your plan")).to_have_count(0)
        _fill_sign_up(page, email)
        expect(page.get_by_text("to choose your plan")).to_be_visible()
        page.goto(_emailed(capsys, "verify"))
        expect(page.get_by_role("heading", name="Choose your plan")).to_be_visible()
        cards = page.locator(".price-card")
        expect(cards.locator(".price-name")).to_have_text(["Free", "Starter", "Member"])
        _priced(cards)
        _each_lists_all_it_gives(cards)
        _one_line_each(page)
        expect(cards.last.locator(".price-note")).to_have_text("Card needed. Cancel any time.")
        # The price kept for life, in a band on each paid card that is read without reading.
        expect(cards.locator(".price-band")).to_have_count(2)
        # On a phone the offer comes first: Member, then Starter, then Free.
        tops = cards.evaluate_all("cards => cards.map((card) => card.getBoundingClientRect().top)")
        assert tops[2] < tops[1] < tops[0], tops
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        # Three to a row on a small laptop, the narrowest each card gets, and still a line each.
        page.set_viewport_size({"width": 1024, "height": 844})
        tops = cards.evaluate_all("cards => cards.map((card) => card.getBoundingClientRect().top)")
        assert abs(tops[0] - tops[2]) < 40, f"three to a row: {tops}"
        _only_what_each_gives_and_the_bonus(cards, 4, 4, 6)
        expect(cards.last.locator(".everything")).to_be_visible()
        _one_line_each(page)
        page.set_viewport_size({"width": 390, "height": 844})
        _starter_without_a_trial(page, cards)
        page.goto(f"{base}/#/settings")
        expect(page.get_by_role("heading", name="Choose your plan")).to_be_visible()
        _pick_free(page)

        # The Member card's link from the landing page: the email's link opens the plan page on the checkout,
        # its price large over it, and the way back is to the cards.
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        page.goto(f"{base}/#/signup?plan=member")
        _fill_sign_up(page, f"member.{email}")
        link = _emailed(capsys, "verify")
        assert link.endswith("&plan=member")
        page.goto(link)
        expect(page.get_by_role("heading", name="Start your membership")).to_be_visible()
        expect(page.locator(".plan-price")).to_have_text("£4.99 a month, after 7 days free")
        expect(page.get_by_text("Payments aren't set up yet. Pick Free for now.")).to_be_visible()
        page.get_by_role("button", name="← Back to the plans").click()
        _pick_free(page)
        browser.close()


def _each_lists_all_it_gives(cards) -> None:
    """One under another on a phone, where the membership comes first: how many new jobs the plan sees at
    once, by Admin's figures (owner, 2026-12-23), then all else it gives, the cards' further down too, where
    "Everything in Starter plan" spoke of a card not come to yet (owner, 2026-12-25)."""
    lines = [card.locator(".price-list li:visible .line") for card in cards.all()]
    expect(lines[0].first).to_contain_text("1 in 5")
    expect(lines[1].first).to_contain_text("1 in 2")
    _only_what_each_gives_and_the_bonus(cards, 4, 6, 10)
    free, starter, member = (set(each.all_inner_texts()) for each in lines)
    assert len(free - starter) == len(starter - member) == 1, f"all but how soon: {free}, {starter}, {member}"


def _only_what_each_gives_and_the_bonus(cards, free: int, starter: int, member: int) -> None:
    """Free gives its share and a line for each thing every account has, Starter its share and what it adds,
    and the membership its bonus apart; nothing a plan lacks is said (owner, 2026-12-23, of the lines each
    card crossed out: "that might be too much")."""
    expect(cards.first.locator(".price-list li:visible")).to_have_count(free)
    expect(cards.nth(1).locator(".price-list li:visible")).to_have_count(starter)
    expect(cards.last.locator(".price-list li:visible")).to_have_count(member)
    expect(cards.last.locator(".price-list li.bonus .line")).to_have_text("Official ATS checks")


def _priced(cards) -> None:
    """Each paid card's price as Stripe has it, crossed out from the operator's figure with the saving worked
    out, and the membership's free days on a tab at its top."""
    expect(cards.last).to_contain_text("£4.99")
    expect(cards.last.locator(".price-badge")).to_have_text("7 days free")
    expect(cards.last.locator(".price-was s")).to_have_text("£29.99")
    expect(cards.last.locator(".price-was em")).to_have_text("83% off")
    expect(cards.nth(1).locator(".price-amount")).to_contain_text("£2.99")
    expect(cards.nth(1).locator(".price-was")).to_have_text("Was £18.99 84% off")


def _starter_without_a_trial(page, cards) -> None:
    """A free trial on the membership alone: Starter is billed from its first day (owner, 2026-11-17), so
    its card says no free days, and neither does its own payment page."""
    expect(cards.last.locator(".price-after")).to_have_text("after your 7-day free trial")
    expect(cards.nth(1).locator(".price-after")).to_have_count(0)
    expect(cards.nth(1).locator(".price-badge")).to_have_count(0)
    expect(cards.nth(1).locator(".price-note")).to_have_text("Card needed. Cancel any time.")
    cards.nth(1).get_by_role("button", name="Get Starter").click()
    expect(page.get_by_role("heading", name="Start with Starter")).to_be_visible()
    expect(page.locator(".plan-price")).to_have_text("£2.99 a month")
    expect(page.get_by_text("Paid securely through Stripe. Cancel any time.")).to_be_visible()
    page.get_by_role("button", name="← Back to the plans").click()


def test_sign_up_confirm_sign_in_and_reset_the_password(site, capsys):
    """The whole way in, as a new person goes: an affiliate's link (owner, 2026-12-17), whose code is still
    theirs through the landing page and sign-up loaded again; sign up, open the emailed link, sign out and
    back in, forget the password, set a new one from the emailed link, and sign in with it while the old one
    is refused."""
    from libs.db import database

    base, _, _ = site
    email = f"jordan.{uuid.uuid4().hex[:8]}@example.com"
    old, new = "correct-horse-battery-9", "a-new-pass-phrase-7"

    def step(name: str, act, then) -> None:  # the name says which step a failure is in
        act()
        expect(then).to_be_visible()

    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        context = browser.new_context(**STILL, viewport={"width": 390, "height": 844})
        page = context.new_page()
        mine = page.get_by_role("heading", name="Your CV")

        def sign_in(password: str) -> None:
            page.get_by_label("Email").fill(email)
            page.get_by_label("Password").fill(password)
            page.get_by_role("button", name="Sign in").click()

        page.goto(f"{base}/?code=ANNA20")
        page.locator('a[href="/signup"]').first.click()
        expect(page.get_by_label("Email")).to_be_visible()
        page.reload()
        step("sign up", lambda: _fill_sign_up(page, email, old),
             page.get_by_role("heading", name="Check your email"))
        assert database().users.find_one({"email": email})["joined_with"] == "ANNA20"
        step("confirm", lambda: page.goto(_emailed(capsys, "verify")),
             page.get_by_role("heading", name="Choose your plan"))
        step("plan", lambda: page.get_by_role("button", name="Start free").click(), mine)

        # Signed out as a new visit is: no cookies, and the page loaded afresh.
        def fresh(route: str) -> None:
            context.clear_cookies()
            page.goto("about:blank")
            page.goto(f"{base}/#/{route}")

        fresh("signin")
        step("sign in", lambda: sign_in(old), mine)

        fresh("forgot")
        page.get_by_label("Email").fill(email)
        step("forgot", lambda: page.get_by_role("button", name="Send reset link").click(),
             page.get_by_text("a reset link is on its way"))
        page.goto(_emailed(capsys, "reset"))
        page.get_by_label(re.compile(r"^New password")).fill(new)
        page.get_by_label("Confirm new password").fill(new)
        step("reset", lambda: page.get_by_role("button", name="Set password").click(),
             page.get_by_role("heading", name="Password reset"))

        fresh("signin")
        sign_in(old)
        expect(page.get_by_text("Email or password is incorrect.")).to_be_visible()
        page.get_by_label("Password").fill(new)
        step("sign in again", lambda: page.get_by_role("button", name="Sign in").click(), mine)
        browser.close()


def _upload(page) -> None:
    """The first screen: the CV, then on to what was read off it."""
    page.locator("label.drop", has_text="Upload your CV").locator("input").set_input_files(
        files=[{"name": "cv.txt", "mimeType": "text/plain", "buffer": CV.encode()}])
    expect(page.get_by_text("cv.txt")).to_be_visible()
    page.get_by_role("button", name="Next").click()
    expect(page.get_by_role("button", name="Show me my jobs")).to_be_visible()


def _a_photo_while_setting_up(page, email: str) -> None:
    """Under the CV, their photo for CVs, with no switch to find (owner, 2026-12-10: "not as something you
    need to tick but as something that clearly appears"): added, it is on their CVs; taken away, off them."""
    from libs.db import database

    users = database().users
    photo = page.locator(".photo-pick")
    expect(photo.get_by_role("switch")).to_have_count(0)
    with page.expect_response(lambda answer: answer.url.endswith("/templates/photo")):
        photo.locator("input[type=file]").set_input_files(files=_A_PHOTO)
    expect(photo.locator(".photo-frame img")).to_be_visible()
    assert users.find_one({"email": email})["cv_photo"] is True
    with page.expect_response(lambda answer: answer.url.endswith("/templates/photo")):
        photo.get_by_role("button", name="Remove photo").click()
    expect(photo.locator(".photo-frame img")).to_have_count(0)
    assert users.find_one({"email": email})["cv_photo"] is False


def _onboard(page) -> None:
    """The two screens (2026-12-04): the CV, and what was read off it to check, out by the button that opens
    the jobs."""
    _upload(page)
    # Read off the CV by rules: their name, and the job they do as a green word.
    expect(page.get_by_label("Your name")).to_have_value("Jordan Ellery")
    expect(page.locator(".word.green", has_text="backend engineer").first).to_be_visible()
    # A third green word: a search takes at least three.
    page.get_by_label(f"Add to: {WANT}").fill("golang")
    page.get_by_label(f"Add to: {WANT}").press("Enter")
    page.get_by_role("button", name="Show me my jobs").click()
    expect(page.locator(".menu")).to_be_visible()


def _bookmarks(page) -> None:
    """Save, in the corner of a job (owner, 2026-11-15; in words since 2026-12-05): tapped, the job stays on
    the Jobs page and is under Saved too, shown as it is there, Saved a place of the menu (2026-12-04). Taken
    off there, it can be put straight back; left off, it is gone from there the next time. A refresh loses
    nothing."""
    def card(title):
        return page.locator("article.job-card").filter(has=page.get_by_role("button", name=title, exact=True))

    menu = page.locator(".menu")
    menu.get_by_role("link", name="Saved").click()
    expect(page.get_by_role("heading", name="No saved jobs yet")).to_be_visible()
    expect(page.locator(".menu .place[aria-current=page]")).to_have_text("Saved", use_inner_text=True)
    menu.get_by_role("link", name="Jobs").click()

    card(TITLES[0]).get_by_role("button", name="Save for later").click()
    on = card(TITLES[0]).get_by_role("button", name="Remove from Saved")
    expect(on).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(page.locator("article.job-card")).to_have_count(2)

    menu.get_by_role("link", name="Saved").click()
    expect(page.get_by_role("heading", name="1 saved job")).to_be_visible()
    expect(card(TITLES[0]).locator(".why")).to_have_text("Your words: backend engineer")
    expect(card(TITLES[0]).get_by_role("link", name="Apply on Test")).to_be_visible()
    card(TITLES[0]).get_by_role("button", name="Remove from Saved").click()
    card(TITLES[0]).get_by_role("button", name="Save for later").click()
    page.reload()
    expect(page.get_by_role("heading", name="1 saved job")).to_be_visible()

    card(TITLES[0]).get_by_role("button", name="Remove from Saved").click()
    menu.get_by_role("link", name="Jobs").click()
    expect(card(TITLES[0]).get_by_role("button", name="Save for later")).to_be_visible()
    menu.get_by_role("link", name="Saved").click()
    expect(page.get_by_role("heading", name="No saved jobs yet")).to_be_visible()
    menu.get_by_role("link", name="Jobs").click()
    expect(page.get_by_role("heading", name="2 jobs match your keywords")).to_be_visible()


def _marks(page) -> None:
    """Nobody applies here: a job opens on the site it was posted on, in a tab of its own (owner,
    2026-11-06), and its card then asks whether they applied (2026-12-04): Not yet puts its buttons back,
    "I applied" takes the job away with an Undo, and is counted; "Skip" takes it away with
    an Undo too, where it asked first (owner, 2026-12-04). A job applied to stays away after a refresh; one
    taken back, from Skip or from Applied, stays."""
    def card(title):
        return page.locator("article.job-card").filter(has=page.get_by_role("button", name=title, exact=True))

    apply = card(TITLES[0]).get_by_role("link", name="Apply on Test")
    expect(apply).to_have_attribute("href", re.compile(r"^https://jobs\.example\.com/"))
    page.context.route("https://jobs.example.com/**", lambda route: route.fulfill(body="The posting"))
    asked = card(TITLES[0]).get_by_role("group", name="Did you apply?")
    for answer in ("Not yet", "I applied"):
        with page.expect_popup() as posting:
            apply.click()
        posting.value.close()
        if answer == "Not yet":
            asked.get_by_role("button", name=answer).click()
            expect(asked).to_have_count(0)
    _mark_applied(page, card(TITLES[0]))
    expect(page.get_by_text(f"Moved to Applied: {TITLES[0]}")).to_be_visible()
    expect(page.locator(".menu .place-count")).to_have_text("1")
    expect(page.get_by_role("heading", name="1 job matches your keywords")).to_be_visible()
    card(TITLES[1]).get_by_role("button", name="Skip").click()
    expect(page.get_by_role("heading", name="0 jobs match your keywords")).to_be_visible()
    page.locator("article.gone", has_text=f"Skipped: {TITLES[1]}").get_by_role("button", name="Undo").click()
    expect(card(TITLES[1])).to_be_visible()
    _mark_applied(page, card(TITLES[1]))
    page.locator("article.gone", has_text=f"Applied: {TITLES[1]}").get_by_role("button", name="Undo").click()
    expect(card(TITLES[1])).to_be_visible()

    page.reload()
    expect(card(TITLES[1])).to_be_visible()
    expect(card(TITLES[0])).to_have_count(0)


def _alert_links(page, base: str, ids: dict[str, int]) -> None:
    """Where an alert lands: its job first and marked, or a job no longer theirs said plainly — and
    every in-app notification opens the page it names, not a route that no longer exists."""
    from libs import notify

    cards = page.locator("article.job-card")
    page.goto(f"{base}/#/feed?job={ids[TITLES[1]]}")
    expect(cards.first.get_by_role("button", name=TITLES[1], exact=True)).to_be_visible()
    expect(cards.first).to_have_class(re.compile(r"\bfocus\b"))
    page.goto(f"{base}/#/feed?job={ids[TITLES[2]]}")
    gone = page.locator("article.job-card.focus")
    expect(gone).to_contain_text("This job is not in your list any more")
    expect(gone.get_by_role("button", name="Make my CV")).to_be_visible()

    for event in vars(notify).values():
        if isinstance(event, notify.Event) and event.url:
            page.goto(f"{base}{event.url}")
            if event.url == "/upgrade":
                # The membership's own page, apart from the places in the bar.
                expect(page.get_by_role("heading", name=re.compile(r"\bmember\b"))).to_be_visible()
            else:
                expect(page.locator(".menu a[aria-current=page]")).to_have_attribute("href", event.url)


def _lego_in_denmark(form) -> None:
    """The new alert's form filled as the Jobs page's filters are: My search's words and countries, for this
    alert alone to change (no word, and Denmark in place of Germany); the company under "More filters", folded
    while none of its filters is on."""
    form.get_by_label("Name").fill("LEGO in Denmark")
    words = form.get_by_role("button", name=re.compile("^Remove "))
    expect(form.get_by_role("button", name="Remove backend engineer")).to_be_visible()
    for left in reversed(range(words.count())):
        words.first.click()
        expect(words).to_have_count(left)
    countries = form.get_by_role("group", name="Country")
    expect(countries.get_by_role("button", name="Germany")).to_have_attribute("aria-pressed", "true")
    countries.get_by_role("button", name="Denmark").click()
    countries.get_by_role("button", name="Germany").click()
    expect(countries.get_by_role("button", name="Germany")).to_have_attribute("aria-pressed", "false")
    expect(form.get_by_role("group", name="Job sites")).to_have_count(0)
    form.get_by_role("button", name="More filters").click()
    form.get_by_label("Add to: Companies").fill("LEGO")
    form.get_by_label("Add to: Companies").press("Enter")
    form.get_by_role("button", name="Make this notification").click()


def _sites_folded_and_delete_inside(page, card) -> None:
    """The job sites are under "More filters", as on the Jobs page, open where one of its filters is on (this
    alert's company); Delete is inside Change, at the sheet's foot with Save, away from the buttons tapped
    every day (2026-12-04). Saved from that foot, outside the form it sends, what the alert would have found
    is said in a toast that goes by itself."""
    expect(card.get_by_role("button", name=re.compile("Delete"))).to_have_count(0)
    card.get_by_role("button", name="Change").click()
    form = page.get_by_role("dialog", name=re.compile("^Change"))
    expect(form.get_by_role("button", name="More filters")).to_have_attribute("aria-expanded", "true")
    sites = form.get_by_role("group", name="Job sites")
    linkedin = sites.get_by_role("button", name="LinkedIn")
    linkedin.click()
    expect(linkedin).to_have_attribute("aria-pressed", "true")
    _readable_under_the_pointer(linkedin)
    # The clock is the test's from here, so the time a toast stays is passed, not waited for.
    page.clock.install()
    form.get_by_role("button", name="Save").click()
    expect(form).to_have_count(0)
    toasts = page.locator(".toast")
    expect(toasts).to_have_count(1)
    # Left alone: the pointer off it, as a finger lifts. One resting where it lands holds it, on purpose
    # (`toast.tsx`), and on a phone the toast came to rest under the button just pressed (2026-11-18).
    page.mouse.move(1, 1)
    page.clock.run_for(TOAST_MS)
    expect(toasts).to_have_count(0)
    card.get_by_role("button", name="Change").click()
    form.get_by_role("button", name="Delete this notification").click()
    expect(form).to_have_count(0)
    expect(card).to_have_count(0)


def _alert_card(page, name: str):
    """One alert's card on the Alerts page, by its name."""
    return page.locator("li.alert-card").filter(has=page.locator(".alert-name", has_text=name))


def _alerts_on_an_iphone(browser, page, base: str) -> None:
    """An iPhone or iPad outside its home screen is told what to do, not failed: on the card of an alert that
    sends to the phone, and inside it, where the phone is set up (owner, 2026-11-19)."""
    for agent in (IPHONE, IPAD):
        apple = browser.new_context(**STILL, storage_state=page.context.storage_state(), user_agent=agent)
        apple.add_init_script("delete window.PushManager;"
                              "Object.defineProperty(navigator, 'maxTouchPoints', {get: () => 5})")
        settings = apple.new_page()
        settings.goto(f"{base}/#/alerts")
        mine = _alert_card(settings, "My search")
        expect(mine).to_contain_text("No phone gets these yet. Open it on your phone and save it.")
        mine.get_by_role("button", name="Change").click()
        expect(settings.get_by_text("On an iPhone, add this site to your Home Screen first")).to_be_visible()


def _more(page, base: str) -> None:
    """More than a page of matches: the first page, then the rest on "Show more jobs", none twice."""
    from libs.db import database

    _jobs(database(), "more", [f"Backend Engineer {n}" for n in range(30)])
    page.goto(f"{base}/#/")
    cards = page.locator("article.job-card")
    # The two they matched, less the one they applied to.
    expect(page.get_by_role("heading", name="31 jobs match your keywords")).to_be_visible()
    expect(cards).to_have_count(25)
    page.get_by_role("button", name="Show more jobs").click()
    expect(cards).to_have_count(31)
    expect(page.get_by_role("button", name="Show more jobs")).to_have_count(0)


def _closes_for_good(page, card, view) -> None:
    """Closed, not shut and left in the page: the job opens again when tapped (2026-11-03)."""
    expect(page.locator("dialog.sheet")).to_have_count(0)
    card.locator("h3 button.title").click()
    expect(view).to_be_visible()
    view.get_by_role("button", name="Close").click()
    expect(page.locator("dialog.sheet")).to_have_count(0)


def _jobs(db, run: str, titles) -> dict[str, int]:
    from libs.db import insert, now
    from libs.db.models import CorpusJob

    return {title: insert(db, CorpusJob(
                url=f"https://jobs.example.com/{run}/{n}", source="test", title=title, company="Acme",
                location="Berlin, Germany", country="DE", city="Berlin", is_remote=True, language="en",
                first_seen_at=now(), described_at=now(),
                description=f"{title}. Python, Postgres, on call one week in six.")).id
            for n, title in enumerate(titles)}


def _serve(app, monkeypatch):
    """Uvicorn on a thread, and on another the two workers' lanes in turn: the documents written, and the
    changes to them printed again. Returns the address and a way to stop both."""
    import uvicorn

    from libs.db import database
    from libs.queue.worker import WorkerStats, run_once
    from services.docgen.__main__ import handle, render

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    base = f"http://localhost:{port}"
    monkeypatch.setenv("PUBLIC_URL", base)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    finished = threading.Event()

    def docgen() -> None:
        while not finished.is_set():
            ran = [run_once(database(), lane, f"e2e-{lane}", does, WorkerStats())
                   for lane, does in (("docgen", handle), ("render", render))]
            if not any(ran):
                finished.wait(0.2)

    threads = [threading.Thread(target=server.run, daemon=True), threading.Thread(target=docgen, daemon=True)]
    for thread in threads:
        thread.start()
    while not server.started:
        time.sleep(0.05)

    def stop() -> None:
        finished.set()
        server.should_exit = True
        for thread in threads:
            thread.join(timeout=10)

    return base, stop


def test_an_alert_is_made_for_a_company_and_shows_what_it_found(site, capsys):
    """Alerts (owner, 2026-11-17), on a phone: every account starts with My search; a new alert follows a
    company in a country, made from one form with the Jobs page's filters (owner, 2026-12-08), My search's
    words shown as its own until they are changed there; and once a job of theirs is read, the alert's own
    page lists it."""
    from libs.alerts import route
    from libs.db import database, insert, now
    from libs.db.models import Alert, AlertCursor, CorpusJob, CountedMap, UserJobState

    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        database().users.update_one({"email": email},
                                    {"$set": {"subscription_status": "active", "active": True}})
        # A Danish job from another site, outside the Germany My search took from the CV: an alert reaches
        # beyond it (owner, 2026-12-08), and its form offers every country and site with jobs, as counted.
        insert(database(), CorpusJob(url=f"https://jobs.example.com/{uuid.uuid4()}", source="linkedin",
                                     title="Backend Engineer", company="Acme", location="Copenhagen, Denmark",
                                     country="DK", city="Copenhagen", language="en", first_seen_at=now(),
                                     described_at=now(), description="Backend Engineer. Python."))
        database()[CountedMap.COLLECTION].delete_many({})  # as a harvest run later
        page.goto(f"{base}/#/alerts")
        expect(page.get_by_role("heading", name="Notifications", exact=True)).to_be_visible()
        expect(page.locator(".alert-name", has_text="My search")).to_be_visible()

        page.get_by_role("button", name="New notification").click()
        form = page.get_by_role("dialog", name="New notification")
        _lego_in_denmark(form)
        expect(form).to_have_count(0)
        said = "“LEGO in Denmark” would have found nothing in the last 7 days."
        toasts = page.locator(".toast")
        expect(toasts.get_by_text(said)).to_be_visible()
        toasts.get_by_role("button", name="Close").click()
        expect(toasts).to_have_count(0)
        card = _alert_card(page, "LEGO in Denmark")
        expect(card).to_contain_text("Denmark · LEGO")
        expect(card).to_contain_text("Nothing found yet")
        _fits(page)

        db = database()
        read = now() - timedelta(minutes=5)
        # Made before the job was read: an alert announces what is new after it.
        db[Alert.COLLECTION].update_many({}, {"$set": {"created_at": read - timedelta(hours=1)}})
        brick = insert(db, CorpusJob(url=f"https://jobs.example.com/{uuid.uuid4()}", source="linkedin",
                                     country="DK", title="Brick Designer", company="The LEGO Group",
                                     description="Design bricks. " * 30,
                                     first_seen_at=read, described_at=read, posted_at=read))
        db[AlertCursor.COLLECTION].update_one({"_id": "0"}, {"$set": {"at": read - timedelta(minutes=1)}},
                                             upsert=True)
        route(db)
        # What the LEGO alert caught, not how many were caught in all: My search catches the page's own
        # Backend Engineer jobs too once they are `SETTLE` old, which a slower run reaches first.
        lego = db[Alert.COLLECTION].find_one({"name": "LEGO in Denmark"})["_id"]
        assert db[UserJobState.COLLECTION].distinct("job_id", {"alerts": lego}) == [brick.id]

        page.reload()
        card.get_by_role("button", name="See what it found").click()
        expect(page.get_by_role("heading", name="LEGO in Denmark")).to_be_visible()
        expect(page.get_by_role("button", name="Brick Designer", exact=True)).to_be_visible()
        page.get_by_role("button", name="← All notifications").click()
        card.get_by_role("switch").uncheck()
        expect(card.get_by_text("Off", exact=True)).to_be_visible()

        _sites_folded_and_delete_inside(page, card)
        assert db[Alert.COLLECTION].find_one({"name": "LEGO in Denmark"}) is None
        browser.close()



def test_a_phone_is_asked_to_install_the_app_once_a_visit_until_it_is_and_told_why(site, capsys):
    """Owner, 2026-11-17: installing the app pushed on a phone for Starter and Member, "in front of users
    until they do install it", with the benefits. On an iPhone: the sheet rises by itself once a visit, saying
    why and how (Share, Add to Home Screen); "Get the app" stays first in the account's sheet (owner,
    2026-12-03: out of the bar up top); a new visit asks again; and opened from the home screen, the app asks
    nothing."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        context = browser.new_context(**STILL, viewport={"width": 390, "height": 844}, user_agent=IPHONE,
                                      has_touch=True, is_mobile=True)
        page = context.new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)

        sheet = page.get_by_role("dialog", name="Get the Mahoraga app")
        expect(sheet).to_be_visible()
        expect(sheet).to_contain_text("On an iPhone, they only arrive through the app.")
        expect(sheet.get_by_role("list", name="How to add it").get_by_role("listitem")).to_have_count(3)
        expect(sheet).to_contain_text("Tap Add to Home Screen")
        sheet.get_by_role("button", name="Got it").click()
        expect(sheet).to_have_count(0)
        _asked_again_only_by_hand(page, sheet)

        again = context.new_page()
        again.goto(f"{base}/#/")
        expect(again.get_by_role("dialog", name="Get the Mahoraga app")).to_be_visible()
        again.close()
        _opened_as_the_app(context, base)
        browser.close()


def _asked_again_only_by_hand(page, sheet) -> None:
    """Said "not now", the same visit is not asked by itself again; "Get the app" is the account sheet's first
    row, and opens it."""
    _opened_and_left_a_minute(page, page.url)
    expect(sheet).to_have_count(0)
    assert _offers_the_app(page), "the account's sheet has no Get the app"
    page.get_by_role("button", name="Account", exact=True).click()
    page.get_by_role("dialog", name="Account").get_by_role("button", name="Get the app").click()
    expect(page.get_by_role("dialog", name="Account")).to_have_count(0)
    expect(sheet).to_be_visible()
    sheet.get_by_role("button", name="Got it").click()


def _offers_the_app(page) -> bool:
    """Whether a phone's account sheet starts with "Get the app", as it does while the phone is asked to
    install (owner, 2026-11-17, and again 2026-12-11: "make sure get the app remains the first in mores
    row")."""
    page.get_by_role("button", name="Account", exact=True).click()
    rows = page.get_by_role("dialog", name="Account").locator(".more-row .place-name")
    expect(rows.first).to_be_visible()
    first = rows.first.inner_text()
    page.keyboard.press("Escape")
    expect(rows).to_have_count(0)
    return first == "Get the app"


def _opened_as_the_app(context, base: str) -> None:
    """Opened from the home screen (an iPhone's `navigator.standalone`), the app asks nothing. The phone's
    browser asks on, the app opened or not: an iPhone's cannot tell whether it is still there, and one
    installed and deleted is asked for again (owner, 2026-11-18: "it appears if the app is not on a device,
    even after its been installed once but deleted"). It was asked never again, on any phone of theirs."""
    app = context.new_page()
    app.add_init_script("Object.defineProperty(navigator, 'standalone', {get: () => true})")
    _opened_and_left_a_minute(app, f"{base}/#/")
    expect(app.get_by_role("dialog", name="Get the Mahoraga app")).to_have_count(0)
    assert not _offers_the_app(app), "the app offers itself"
    browser_tab = context.new_page()
    browser_tab.goto(f"{base}/#/")
    expect(browser_tab.get_by_role("heading", name="2 jobs match your keywords")).to_be_visible()
    asks = browser_tab.get_by_role("dialog", name="Get the Mahoraga app")
    asks.get_by_role("button", name="Got it").click()
    assert _offers_the_app(browser_tab), "the phone's browser stopped asking"


def test_the_browsers_offer_installs_the_app_and_a_laptop_or_a_free_plan_is_not_asked(site, capsys):
    """Where the browser offers to install (`beforeinstallprompt`, Chrome on Android), the sheet's own button
    asks it, and installed, it is said and asked no more. A phone whose browser says the app is on it is not
    asked, by the manifest naming the app; a laptop is not asked, nor a plan without alerts."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        phone = browser.new_context(**STILL, viewport={"width": 390, "height": 844}, has_touch=True,
                                    is_mobile=True)
        page = phone.new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        sheet = page.get_by_role("dialog", name="Get the Mahoraga app")
        expect(sheet.get_by_role("list", name="How to add it")).to_be_visible()

        laptop = browser.new_context(**STILL, viewport={"width": 1280, "height": 800})
        laptop.add_cookies(phone.cookies())
        desk = laptop.new_page()
        _opened_and_left_a_minute(desk, f"{base}/#/")
        expect(desk.get_by_role("dialog", name="Get the Mahoraga app")).to_have_count(0)

        # The browser's offer, as Chrome makes it once the site can be installed.
        page.evaluate("""() => {
            const offer = new Event("beforeinstallprompt", {cancelable: true});
            offer.prompt = async () => { window.asked = true; };
            offer.userChoice = Promise.resolve({outcome: "accepted"});
            window.dispatchEvent(offer);
        }""")
        sheet.get_by_role("button", name="Install the app").click()
        assert page.evaluate("window.asked") is True, "the browser's own question was not asked"
        page.evaluate("window.dispatchEvent(new Event('appinstalled'))")
        expect(sheet).to_have_count(0)
        expect(page.get_by_text("Mahoraga is on your home screen.")).to_be_visible()
        assert not _offers_the_app(page), "installed, and still offered"
        _a_phone_with_the_app_is_not_asked(browser, phone, base)
        _a_free_phone_is_not_asked(browser, base, f"free.{email}", capsys)
        browser.close()


def _a_phone_with_the_app_is_not_asked(browser, phone, base: str) -> None:
    """Chrome on Android tells a page whether its own app is on the phone, if the manifest names it."""
    import json

    manifest = json.loads(phone.request.get(f"{base}/manifest.webmanifest").text())
    assert {"platform": "webapp", "url": "/manifest.webmanifest"} in manifest.get("related_applications", [])
    other = browser.new_context(**STILL, viewport={"width": 390, "height": 844}, has_touch=True,
                                is_mobile=True)
    other.add_cookies(phone.cookies())
    other.add_init_script("navigator.getInstalledRelatedApps = async () => [{platform: 'webapp'}]")
    page = other.new_page()
    _opened_and_left_a_minute(page, f"{base}/#/")
    expect(page.get_by_role("dialog", name="Get the Mahoraga app")).to_have_count(0)
    assert not _offers_the_app(page), "on the phone, and still offered"
    other.close()


def _a_free_phone_is_not_asked(browser, base: str, email: str, capsys) -> None:
    """The app carries alerts, which a free plan has none of (owner: "users that are starter or member")."""
    phone = browser.new_context(**STILL, viewport={"width": 390, "height": 844}, has_touch=True,
                                is_mobile=True)
    page = phone.new_page()
    _sign_up(page, base, email, capsys, member=False)
    _onboard(page)
    _opened_and_left_a_minute(page, page.url)
    expect(page.get_by_role("dialog", name="Get the Mahoraga app")).to_have_count(0)
    assert not _offers_the_app(page), "a free plan offered the app"


def _opened_and_left_a_minute(page, address: str) -> None:
    """Jobs opened at `address` and, its list read, left alone for a minute: far past the moment the sheet
    that asks for the app waits before it rises (0.8 s, `web/src/install.tsx`). The clock is the test's, set
    before the page loads, so the minute is passed, not waited for: a sheet not up after it is not coming."""
    page.clock.install()
    page.goto(address)
    expect(page.get_by_role("heading", name=re.compile(r"^\d+ jobs? match"))).to_be_visible()
    page.clock.run_for(60_000)
    _drawn(page)


def test_the_site_installs_as_an_app_and_a_job_it_pushes_shows_the_wheel(site, capsys, tmp_path, monkeypatch):
    """Alerts on the phone without an app store (owner, 2026-11-17: "download it through chrome as a mini
    app"): Chrome finds nothing missing to install the site, and an alert that sends to the phone offers it; a
    job pushed to the phone shows the app's icon, and the wheel in the status bar; and the tab that turned
    notifications on is the service worker's at once, so tapping one can take that tab to the job. Before: two
    icons missing, so never offered, a notification with neither, and a tab the worker could not move.
    Notifications are asked for by saving an alert that sends to the phone (owner, 2026-11-19), with no button
    of their own."""
    import json

    base, email, ids = site
    with sync_api.sync_playwright() as playwright:
        # A profile of its own: Chrome offers no install to a private window, which a new context is.
        context = playwright.chromium.launch_persistent_context(
            tmp_path, **STILL, executable_path=CHROME, headless=True, viewport={"width": 390, "height": 844})
        context.grant_permissions(["notifications"], origin=base)
        page = context.new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        cdp = context.new_cdp_session(page)
        assert cdp.send("Page.getInstallabilityErrors")["installabilityErrors"] == []
        page.goto(f"{base}/#/alerts")
        mine = _alert_card(page, "My search")
        mine.get_by_role("button", name="Change").click()
        form = page.get_by_role("dialog", name="Change “My search”")
        expect(form.get_by_role("button", name="Install the app")).to_be_visible()
        _fits(page)
        form.get_by_role("button", name="Close").click()

        workers: list[dict] = []
        cdp.on("ServiceWorker.workerRegistrationUpdated",
               lambda event: workers.extend(event["registrations"]))
        cdp.send("ServiceWorker.enable")
        # What turning notifications on registers (`src/push.ts`); the subscription itself needs a push
        # service, which a headless browser has none of.
        assert page.evaluate("""async () => {
          await navigator.serviceWorker.register("/sw.js");
          await navigator.serviceWorker.ready;
          if (!navigator.serviceWorker.controller) await new Promise((taken) => {
            navigator.serviceWorker.addEventListener("controllerchange", taken);
            setTimeout(taken, 3000);
          });
          return navigator.serviceWorker.controller !== null;
        }"""), "the tab that turned notifications on is not the worker's, so a tap cannot take it to the job"
        worker = next(each for each in workers if not each.get("isDeleted"))
        job = ids[TITLES[0]]
        # What the notifier sends (`services.notifier.card.notification`), as a push service delivers it.
        sent = {"title": "Backend Engineer", "body": "My search · Acme", "url": f"/jobs?job={job}"}
        cdp.send("ServiceWorker.deliverPushMessage", {
            "origin": base, "registrationId": worker["registrationId"], "data": json.dumps(sent)})
        shown = page.evaluate("""async () => {
          const worker = await navigator.serviceWorker.ready;
          for (let tries = 0; tries < 50; tries++) {
            const [shown] = await worker.getNotifications();
            if (shown) return {title: shown.title, body: shown.body, icon: shown.icon, badge: shown.badge,
                               url: shown.data.url};
            await new Promise((later) => setTimeout(later, 100));
          }
          return null;
        }""")
        assert shown == {**sent, "icon": f"{base}/icon-192.png", "badge": f"{base}/badge-96.png"}
        for picture in (shown["icon"], shown["badge"]):
            assert page.request.get(picture).headers["content-type"] == "image/png", picture

        _notifications_asked_by_the_alert(page, mine, form, monkeypatch)
        context.close()


def _notifications_asked_by_the_alert(page, mine, form, monkeypatch) -> None:
    """No button of their own (owner, 2026-11-19): an alert that sends to the phone asks this one as it is
    switched on or saved, and then sends a test from inside it."""
    # Asked for by saving the alert, on a site given no push settings, as the live one was: it ran a night
    # ending in "Notifications are not set up on this site yet" (2026-11-18). Only the browser's push
    # service is stood in for, and it is handed the site's key as Chrome's would be.
    page.add_init_script("""PushManager.prototype.subscribe = async function (options) {
      window.subscribedWith = new Uint8Array(options.applicationServerKey).length;
      window.subscription = {endpoint: "https://push.example.com/e2e", toJSON: () => ({
        endpoint: "https://push.example.com/e2e", keys: {p256dh: "BKey", auth: "secret"}})};
      return window.subscription;
    };
    PushManager.prototype.getSubscription = async () => window.subscription ?? null;""")
    page.reload()
    expect(page.get_by_role("button", name="Turn on notifications")).to_have_count(0)
    expect(mine).to_contain_text("No phone gets these yet.")
    # Its switch turned on asks this phone too, as the owner asked of the switch.
    switch = mine.get_by_role("switch", name="My search on")
    switch.uncheck()
    switch.check()
    expect(mine).not_to_contain_text("No phone gets these yet.")
    assert page.evaluate("window.subscribedWith") == 65, "asked as the switch went on"
    # And saving asks, which the same phone, forgotten, shows.
    from libs.db import database

    database().push_subscriptions.delete_many({})
    page.evaluate("delete window.subscription; window.subscribedWith = 0")
    page.reload()
    expect(mine).to_contain_text("No phone gets these yet.")
    mine.get_by_role("button", name="Change").click()
    expect(form.get_by_text("When you save, this phone asks to allow notifications.")).to_be_visible()
    form.get_by_role("button", name="Save", exact=True).click()
    expect(form).to_have_count(0)
    assert page.evaluate("window.subscribedWith") == 65, "a P-256 point, as `subscribe` takes"
    expect(mine).not_to_contain_text("No phone gets these yet.")
    mine.get_by_role("button", name="Change").click()
    expect(form.get_by_text("On for this phone.")).to_be_visible()

    # And a test, to see one arrive without waiting for a job: sent by the server to this browser alone.
    from libs.notify import push

    pushed = []
    monkeypatch.setattr(push, "webpush", lambda browser, *_, **__: pushed.append(browser["endpoint"]))
    form.get_by_role("button", name="Send a test").click()
    expect(form.get_by_role("status").filter(has_text="Sent.")).to_be_visible()
    assert pushed == ["https://push.example.com/e2e"]


def _fits(page) -> None:
    """Nothing wider than the screen: a phone scrolls down, never across."""
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "the page scrolls sideways"


# ── what the review of 2026-11-20 found in the pages themselves ─────────────────────────────────────────────

def _path(url: str) -> str:
    return urlparse(url).path


def _drawn(page) -> None:
    """Two frames on: whatever an answer changed has been drawn."""
    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))")


def _someone(playwright, site, capsys, *, width: int = 1280, height: int = 900):
    """Somebody new, set up and on their Jobs page, in a browser of their own."""
    base, email, _ = site
    browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
    context = browser.new_context(**STILL, viewport={"width": width, "height": height})
    page = context.new_page()
    _sign_up(page, base, email, capsys)
    _onboard(page)
    expect(page.get_by_role("heading", name="2 jobs match your keywords")).to_be_visible()
    return browser, context, page


def _holding(held: list):
    """A request kept unanswered, to be answered when the test says. A function of our own: the browser's
    driver refuses a builtin (`list.append`) as a handler."""
    def hold(route) -> None:
        held.append(route)
    return hold


def _within(page, path: str) -> None:
    """To another page of the site without loading the site again, as a link or the back button does: what
    the pages have read stays read. (`page.goto` to another address is a new load, starting from nothing.)"""
    page.evaluate(
        "(to) => { history.pushState(null, '', to); dispatchEvent(new PopStateEvent('popstate')); }", path)


def _card(page, title: str):
    return page.locator("article.job-card").filter(has=page.get_by_role("button", name=title, exact=True))


def _applied_sent(response) -> bool:
    """The server's answer to a job marked as applied: once it has come, the mark is kept there."""
    return response.request.method == "PUT" and _path(response.url).endswith("/applied")


def _what_their_plan_lacks_is_locked(page) -> None:
    """Owner, 2026-12-22: what a plan lacks is shown all the same with a lock, and tapped, a pop-up says what
    it is with the way up, which offers the free days a first membership starts with, as the menu's own way up
    does; Notifications is the pop-up, not a page. Each job's match score is there without its number, which
    the server never works out for a plan without scores."""
    expect(page.locator("article.job-card .tag.match").first).not_to_contain_text(re.compile(r"\d/10"))
    page.get_by_role("button", name="Account").click()
    sheet = page.get_by_role("dialog", name="Account")
    expect(sheet.get_by_role("link", name="Try 7 days free")).to_have_attribute("href", "/upgrade")
    sheet.get_by_role("button", name=re.compile("^Notifications")).click()
    locked = page.get_by_role("dialog", name="Notifications")
    expect(locked.get_by_role("link", name="Try 7 days free")).to_have_attribute("href", "/upgrade")
    expect(page).to_have_url(re.compile(r"/jobs$"))
    locked.get_by_role("button", name="Not now").click()
    expect(locked).to_have_count(0)


def _applying(page, card) -> None:
    """A job's posting opened from its card, as a person goes to apply, in a tab of its own closed at once:
    the card then offers its CV and cover letter, and "I applied" (owner, 2026-12-05). A card already asking
    stays."""
    asked = card.get_by_role("group", name="Did you apply?")
    if asked.count():
        return
    with page.expect_popup() as posting:
        card.get_by_role("link", name=re.compile(r"^Apply on ")).click()
    posting.value.close()
    expect(asked).to_be_visible()


def _mark_applied(page, card) -> None:
    """A job marked as applied, as a person does it, once its list is at rest, and back when the server has
    the mark. Two things a click used to hide by waiting a second for the screen to stop moving
    (2026-11-27): a list still being read is drawn again when its answer comes, and the "Moved to Applied"
    line goes with the old drawing, its Undo with it; and Applied reads its list once, so a mark still on
    its way is not on it."""
    expect(page.locator("div.jobs")).not_to_have_attribute("aria-busy", "true")
    _applying(page, card)
    with page.expect_response(_applied_sent):
        card.get_by_role("button", name="I applied").click()


def _skip(page, title: str) -> None:
    _card(page, title).get_by_role("button", name="Skip").click()


def test_a_visitor_is_shown_the_landing_page_before_the_server_has_said_a_word(site):
    """The page that sells was drawn only after two answers in a row, `/dashboard` refused and then the
    sign-in renewed and refused: two round trips of "Loading…" for somebody who has never signed in. A browser
    nobody was signed in on is shown it at once, and the server is asked behind it (`session.ts`)."""
    base, _, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_page(**STILL)
        held = []
        page.route("**/dashboard", _holding(held))

        page.goto(base)

        expect(page.locator(".landing")).to_be_visible()
        assert held, "the premise: the server was asked who this is, and has not answered"
        browser.close()


def test_a_visitor_is_offered_their_language_and_the_site_stays_in_the_one_they_choose(site):
    """Hungarian first (owner, 2026-12-05): a browser that reads Hungarian is offered it over the page, the
    site is read in it from then on, and the picker takes it back to English, which is kept too; `/hu` is the
    Hungarian page at an address of its own, for anybody. No words are pinned: a page in another language is
    one whose root names it and whose headline is not the English one. Where motion is allowed, a switch fades
    the page into the new language (owner, 2026-12-07: "smoother"), and a page loaded any other way does not
    fade."""
    base, _, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        english = browser.new_page(**STILL)
        english.goto(base)
        headline = english.locator(".hero-title")
        expect(headline).to_be_visible()
        expect(english.locator(".language-offer")).to_have_count(0)
        said_in_english = headline.inner_text()

        page = browser.new_page(locale="hu-HU")
        # Whether the browser faded into the page it loaded, as it says to the page itself.
        page.add_init_script(
            "addEventListener('pagereveal', (event) => { window.faded = !!event.viewTransition; })")
        page.goto(base)
        offer = page.locator(".language-offer")
        expect(offer).to_be_visible()
        offer.get_by_role("button").first.click()
        page.wait_for_url(f"{base}/hu")
        expect(page.locator("html")).to_have_attribute("lang", "hu")
        expect(page.locator(".hero-title")).not_to_have_text(said_in_english)
        page.wait_for_function("window.faded !== undefined")
        assert page.evaluate("window.faded"), "the switch faded into the new language"

        # Chosen once, kept: the plain address is in it too, and nothing is offered again. Loaded by the page,
        # not chosen: not faded.
        page.evaluate("setTimeout(() => location.assign('/'))")
        page.wait_for_url(f"{base}/")
        page.wait_for_function("window.faded !== undefined")
        assert page.evaluate("window.faded") is False, "a load that is not a switch is not faded"
        expect(page.locator(".hero-title")).not_to_have_text(said_in_english)
        expect(page.locator("html")).to_have_attribute("lang", "hu")
        expect(offer).to_have_count(0)

        page.locator(".lp-top .language-picker").select_option("en")
        page.wait_for_url(f"{base}/")
        expect(page.locator(".hero-title")).to_have_text(said_in_english)
        page.reload()
        expect(page.locator(".hero-title")).to_have_text(said_in_english)
        expect(page.locator("html")).to_have_attribute("lang", "en")
        expect(offer).to_have_count(0)

        english.goto(f"{base}/hu")
        expect(english.locator(".hero-title")).not_to_have_text(said_in_english)
        expect(english.locator("html")).to_have_attribute("lang", "hu")

        # A section's own page in Hungarian (owner, 2026-12-23: "for hun we can make the pages as well"): the
        # picker takes it to the same section in English, not to the top of the landing page.
        english.goto(f"{base}/hu/how")
        expect(english.locator("#how h1")).to_be_visible()
        english.locator(".lp-top .language-picker").select_option("en")
        english.wait_for_url(f"{base}/how")
        expect(english.locator("html")).to_have_attribute("lang", "en")
        expect(english.locator("#how h1")).to_be_visible()
        browser.close()


def test_a_session_that_cannot_be_renewed_just_now_is_not_read_as_signed_out(site, capsys):
    """Only the server's own "no" is signed out. With the connection gone as the 15-minute pass ran out, the
    renewal failed, the failure was read as that "no", and somebody signed in was shown the landing page,
    their marks kept for a lost connection thrown away with the session. It is said as what it is, and tried
    again.
    And while the server has not answered, somebody who was signed in is not shown the landing page."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser, context, page = _someone(playwright, site, capsys)
        page.goto(f"{base}/#/settings")
        expect(page.get_by_text(email)).to_be_visible()

        context.clear_cookies(name="access_token")
        page.route("**/auth/refresh", lambda route: route.abort())
        page.reload()

        expect(page.get_by_text("Mahoraga can't be reached right now.")).to_be_visible()
        expect(page.locator(".landing")).to_have_count(0)

        page.unroute("**/auth/refresh")
        page.get_by_role("button", name="Try again").click()
        expect(page.get_by_text(email)).to_be_visible()

        held = []
        page.route("**/dashboard", _holding(held))
        page.reload()
        expect(page.get_by_text("Loading…")).to_be_visible()
        assert held, "the premise: the server has not answered"
        expect(page.locator(".landing")).to_have_count(0)
        browser.close()


def _sign_out(page) -> None:
    """Settings' Sign out, and yes to the question it asks first."""
    page.get_by_role("button", name="Sign out").click()
    page.get_by_role("dialog", name="Sign out?").get_by_role("button", name="Sign out").click()


def test_a_tab_follows_whoever_is_signed_in_from_another_tab(site, capsys):
    """One browser, two tabs. Signing out in one left the other drawing the account's pages, and signing in as
    somebody else left it drawing the first account's, from what it had kept, until it was next looked at and
    then for a moment more. A tab is told when another signs out or in, forgets what it kept, and asks the
    server who it is for now. This one is never touched after it opens."""
    base, email, _ = site
    other = f"sam.{uuid.uuid4().hex[:8]}@example.com"
    with sync_api.sync_playwright() as playwright:
        browser, context, first = _someone(playwright, site, capsys)
        first.goto(f"{base}/#/settings")
        expect(first.get_by_text(email)).to_be_visible()

        second = context.new_page()
        second.goto(f"{base}/#/settings")
        _sign_out(second)
        expect(second.locator(".landing")).to_be_visible()

        expect(first.locator(".landing")).to_be_visible()
        expect(first.get_by_text(email)).to_have_count(0)

        second.goto(f"{base}/#/signup")
        _fill_sign_up(second, other)
        second.goto(_emailed(capsys, "verify"))
        expect(second.get_by_role("heading", name="Choose your plan")).to_be_visible()

        expect(first.get_by_role("heading", name="Choose your plan")).to_be_visible()
        browser.close()


def test_a_slow_answer_to_an_earlier_search_is_not_drawn_over_a_newer_one(site, capsys):
    """Two reads under way, and whichever answered last was drawn: the list of the search before, under the
    words of the search now, with its count. The newest read is the one drawn, however late an older one
    answers."""
    with sync_api.sync_playwright() as playwright:
        browser, _, page = _someone(playwright, site, capsys)
        held = []
        page.route(lambda url: _path(url) == "/feed" and "q=nurse" in url, _holding(held))
        search = page.get_by_label("Search your jobs")

        with page.expect_request(lambda request: "q=nurse" in request.url):
            search.fill("nurse")
        with page.expect_response(lambda response: "q=senior" in response.url):
            search.fill("senior")
        expect(page.locator("article.job-card")).to_have_count(1)
        expect(_card(page, TITLES[1])).to_be_visible()

        assert held, "the premise: the earlier search is still unanswered"
        with page.expect_response(lambda response: "q=nurse" in response.url):
            held[0].continue_()
        _drawn(page)

        expect(_card(page, TITLES[1])).to_be_visible()
        expect(page.locator("article.job-card")).to_have_count(1)
        browser.close()


def test_a_job_skipped_is_not_drawn_again_from_the_list_read_before_it_was(site, capsys):
    """Jobs draws at once from what it read last, and that list still had the job just skipped: back on Jobs
    it was there again until a fresh answer came, and with no connection for good. Marked, a job leaves the
    kept list too. The server is kept from answering here, so what is drawn is what was kept."""
    with sync_api.sync_playwright() as playwright:
        browser, _, page = _someone(playwright, site, capsys)
        with page.expect_response(lambda response: "/hidden" in response.url):
            _skip(page, TITLES[1])
        expect(page.locator("article.job-card:not(.gone)")).to_have_count(1)
        held = []
        page.route(lambda url: _path(url) == "/feed", _holding(held))

        _within(page, "/settings")
        expect(page.get_by_role("button", name="Sign out")).to_be_visible()
        with page.expect_request(lambda request: _path(request.url) == "/feed"):
            _within(page, "/jobs")

        expect(_card(page, TITLES[0])).to_be_visible()
        assert held, "the premise: the list on the page is the one kept, the server has not answered"
        expect(_card(page, TITLES[1])).to_have_count(0)
        expect(page.get_by_role("heading", name="1 job matches your keywords")).to_be_visible()
        browser.close()


def test_another_page_opens_at_its_top_and_back_returns_to_where_the_last_one_was(site, capsys):
    """An address here names a page, not a part of one, so the browser left a new page scrolled as far down
    as the last one was: Settings opened at its middle. Another page starts at its top. Going back is the
    browser's own to put right, and is left to it."""
    with sync_api.sync_playwright() as playwright:
        browser, _, page = _someone(playwright, site, capsys, width=1280, height=320)
        page.evaluate("window.scrollTo(0, 140)")
        assert page.evaluate("scrollY") == 140, "the premise: Jobs is long enough to be scrolled"

        page.locator(".menu").get_by_role("button", name="Account").click()
        page.locator(".menu").get_by_role("link", name="Settings").click()
        expect(page.get_by_role("button", name="Sign out")).to_be_attached()
        page.wait_for_function("scrollY === 0", timeout=5000)

        page.go_back()
        expect(page.get_by_role("heading", name="2 jobs match your keywords")).to_be_visible()
        page.wait_for_function("scrollY === 140", timeout=5000)
        browser.close()


def test_the_other_tabs_are_read_ahead_after_the_jobs_list_has_its_answer(site, capsys):
    """Jobs is where everybody lands, and its list was the last of some eighteen requests to leave, behind
    reads that open a hundred postings or parse a CV. What the other tabs read ahead waits for the list's
    first answer, and is still all there: each tab is drawn whole the moment it is opened. The map's outlines
    too, the last to go (owner, 2026-12-08: "loading the map data while on other pages"): its first opening on
    a slow phone waited 1.9 s for them."""
    with sync_api.sync_playwright() as playwright:
        browser, context, first = _someone(playwright, site, capsys)
        # A page of its own, opened as the person comes back: the one they were set up on reads ahead too, the
        # map's outlines last, and was still asking for them as it was loaded again.
        page = context.new_page()
        sent: list[str] = []
        ahead = {"/applied", "/alerts", "/documents", "/templates", "/account", "/jobs/bookmarked",
                 "/map/world"}
        page.on("request", lambda request: sent.append(_path(request.url)))
        held = []
        page.route(lambda url: _path(url) == "/feed", _holding(held))

        with page.expect_response(lambda response: _path(response.url) == "/notifications"):
            page.goto(first.url)
        _drawn(page)
        assert held, "the premise: the list has been asked for and not answered"
        assert not ahead & set(sent), sorted(ahead & set(sent))

        with page.expect_response(lambda response: _path(response.url) == "/map/world"):
            for route in held:
                route.continue_()
        assert ahead <= set(sent), sorted(ahead - set(sent))
        browser.close()


def test_a_link_from_an_email_is_out_of_the_address_once_it_is_used(site, capsys):
    """Both links work once. The confirmation link stayed in the history, so Back led to it again and told
    somebody it had just signed in "That link did not work"; the reset link stayed in the address bar after
    the password was set, for a bookmark or a shared screen to keep."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_page(**STILL)
        page.goto(f"{base}/#/signup")
        _fill_sign_up(page, email)
        page.goto(_emailed(capsys, "verify"))
        expect(page.get_by_role("heading", name="Choose your plan")).to_be_visible()
        assert "token=" not in page.url

        page.go_back()
        _drawn(page)
        assert "token=" not in page.url
        expect(page.get_by_role("heading", name="That link did not work")).to_have_count(0)

        page.goto(f"{base}/#/forgot")
        page.get_by_label("Email").fill(email)
        page.get_by_role("button", name="Send reset link").click()
        page.goto(_emailed(capsys, "reset"))
        page.get_by_label(re.compile(r"^New password")).fill("a-new-pass-phrase-7")
        page.get_by_label("Confirm new password").fill("a-new-pass-phrase-7")
        page.get_by_role("button", name="Set password").click()
        expect(page.get_by_role("heading", name="Password reset")).to_be_visible()
        assert "token=" not in page.url
        browser.close()


# A browser that will not store: what a private window may be.
REFUSES_TO_STORE = ("Storage.prototype.setItem = () => "
                    "{ throw new DOMException('refused', 'QuotaExceededError'); };")


def test_a_browser_that_will_not_store_anything_still_sends_a_skipped_job(site, capsys):
    """A private window can refuse to store. A skipped job was put in storage and sent from storage, so there
    it was never sent at all, and the job came back with the next read. It is sent all the same, and kept for
    as long as the tab is."""
    with sync_api.sync_playwright() as playwright:
        browser, context, page = _someone(playwright, site, capsys)
        context.add_init_script(REFUSES_TO_STORE)
        page.reload()
        expect(page.get_by_role("heading", name="2 jobs match your keywords")).to_be_visible()

        with page.expect_response(lambda response: "/hidden" in response.url, timeout=5000) as sent:
            _skip(page, TITLES[1])
        assert sent.value.ok
        page.reload()
        expect(page.get_by_role("heading", name="1 job matches your keywords")).to_be_visible()
        browser.close()


def test_a_browser_that_will_not_store_anything_still_switches_the_theme(site):
    """And the theme: storing the choice threw in the middle of the switch, which stopped half made, the page
    in the new theme and its button still offering it. It is switched for the visit."""
    base, _, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        context = browser.new_context(**STILL, viewport={"width": 1280, "height": 900})
        context.add_init_script(REFUSES_TO_STORE)
        page = context.new_page()
        page.goto(base)

        page.get_by_role("button", name="Switch to dark mode").first.click()

        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        expect(page.get_by_role("button", name="Switch to light mode").first).to_be_visible()
        browser.close()


def test_a_tab_nobody_is_looking_at_asks_the_server_nothing(site, capsys):
    """The bell asked every minute and a document being made every 800 ms, in every tab left open, looked at
    or not, all day. Neither asks while its tab is hidden, and each asks again when it is looked at again.
    The clock is the test's, so five minutes pass in a moment and none is waited for."""
    from libs.db import database, insert, now
    from libs.db.models import QueueJob

    _, email, ids = site
    with sync_api.sync_playwright() as playwright:
        browser, _, page = _someone(playwright, site, capsys)
        db = database()
        user = db.users.find_one({"email": email})["_id"]
        # A CV being written, as a worker elsewhere holds it: this test's own worker leaves it be.
        job = ids[TITLES[0]]
        insert(db, QueueJob(lane="docgen", user_id=user, dedup_key=f"ai:cv:{job}", state="claimed",
                            payload={"job_id": job, "kind": "cv", "mode": "ai"}, claimed_at=now(),
                            claimed_by="elsewhere"))
        page.clock.install()
        page.reload()
        expect(page.locator(".making-now")).to_be_visible()
        # The answer to the next ask about the document is kept back until the tab is hidden: what the page
        # does with an answer is ask again, and that is what a hidden tab must not do.
        held = []
        page.route(lambda url: "/documents/build/" in url, _holding(held))
        with page.expect_request(lambda request: "/documents/build/" in request.url):
            page.clock.run_for(1000)

        page.evaluate("""() => {
          Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "hidden" });
          document.dispatchEvent(new Event("visibilitychange"));
        }""")
        with page.expect_response(lambda response: "/documents/build/" in response.url):
            held[0].continue_()
        _drawn(page)
        asked: list[str] = []
        page.on("request", lambda request: asked.append(_path(request.url)))
        page.clock.run_for(5 * 60 * 1000)
        _drawn(page)
        assert not [path for path in asked if path == "/notifications" or "/documents/build/" in path], asked

        with page.expect_request(lambda request: _path(request.url) == "/notifications"):
            page.evaluate("""() => {
              delete document.visibilityState;
              document.dispatchEvent(new Event("visibilitychange"));
            }""")
        # One asked about for more than a minute is asked about every ten seconds (`documents.tsx`).
        with page.expect_request(lambda request: "/documents/build/" in request.url):
            page.clock.run_for(10_000)
        browser.close()


def test_admins_reply_link_is_to_the_whole_address_a_visitor_gave(site, capsys):
    """A visitor's address goes into Admin's Reply link as it was typed, and `?`, `&` and `=` are allowed in
    one: `a?cc=boss@…` addressed the reply to `a` and copied in whoever the visitor named."""
    from urllib.parse import unquote

    from libs.db import database, insert
    from libs.db.models import ContactMessage

    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser, _, page = _someone(playwright, site, capsys)
        db = database()
        db.users.update_one({"email": email}, {"$set": {"is_admin": True}})
        sender = "a?cc=boss@example.com"
        insert(db, ContactMessage(user_id=None, email=sender, subject="Hello", message="A question."))

        page.goto(f"{base}/#/admin/messages")
        page.reload()
        page.get_by_text("Hello").click()
        link = page.get_by_role("link", name=f"Reply to {sender}").get_attribute("href")

        to = urlsplit(link)
        assert (to.scheme, unquote(to.path)) == ("mailto", sender), link
        assert set(parse_qs(to.query)) == {"subject"}, link
        browser.close()


def test_an_account_page_asked_for_another_account_never_draws_the_one_before(site, capsys):
    """The page of one account, asked for another, went on drawing the first under the second's address, with
    switches that acted on the second, until its read landed. The second's read is kept from landing here, so
    what is drawn is what the page had."""
    from libs.db import database, insert
    from libs.db.models import User

    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser, _, page = _someone(playwright, site, capsys)
        db = database()
        db.users.update_one({"email": email}, {"$set": {"is_admin": True}})
        mine = db.users.find_one({"email": email})["_id"]
        theirs = insert(db, User(email=f"other.{uuid.uuid4().hex[:8]}@example.com", password_hash="x",
                                 status="active"))
        page.goto(f"{base}/#/admin/users/{mine}")
        page.reload()
        expect(page.get_by_role("heading", name="Jordan Ellery")).to_be_visible()
        held = []
        page.route(lambda url: _path(url) == f"/admin/users/{theirs.id}", _holding(held))

        with page.expect_request(lambda request: _path(request.url) == f"/admin/users/{theirs.id}"):
            _within(page, f"/admin/users/{theirs.id}")

        expect(page.get_by_text("Loading…")).to_be_visible()
        assert held, "the premise: the second account has not been read yet"
        expect(page.get_by_role("heading", name="Jordan Ellery")).to_have_count(0)
        browser.close()


def test_admins_pages_are_sent_only_to_somebody_who_opens_admin(site, capsys):
    """Everybody downloaded Admin: a sixth of the site's script, 24 kB of 144 zipped, for pages a visitor or a
    member has no way into. It is a file of its own, asked for when an admin opens Admin, or has the pointer
    on its link, and by nobody else; and Admin still opens."""
    from libs.db import database

    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser, _, page = _someone(playwright, site, capsys)
        scripts: list[str] = []
        page.on("request", lambda request: scripts.append(_path(request.url)))
        page.reload()
        for place in ("settings", "documents", "applied", ""):
            page.goto(f"{base}/#/{place}")
        expect(page.get_by_role("heading", name="2 jobs match your keywords")).to_be_visible()
        members = {path for path in scripts if path.endswith(".js")}
        assert members, "the premise: the site's script was asked for"

        database().users.update_one({"email": email}, {"$set": {"is_admin": True}})
        page.goto(f"{base}/#/admin")
        page.reload()
        expect(page.locator(".tab.on")).to_be_visible()
        assert {path for path in scripts if path.endswith(".js")} - members, "Admin is in everybody's file"
        browser.close()


def test_the_built_site_holds_no_review_nobody_wrote(built):
    """The stand-in reviews are for the development site. On the built one they were never shown and were all
    there, in the file every visitor downloads: words nobody wrote, under names, one view-source away."""
    source = (built.parent / "src" / "landing" / "reviews.ts").read_text(encoding="utf-8")
    names = re.findall(r'\{ name: "([^"]+)", stars: \d, sample: true', source)
    assert len(names) > 5, "the premise: the stand-ins are still written in the source"

    shipped = "".join(path.read_text(encoding="utf-8") for path in (built / "assets").glob("*.js"))

    assert not [name for name in names if name in shipped]


def test_a_job_opens_with_its_whole_text_at_once_on_jobs_bookmarks_and_applied(site, capsys):
    """Owner, 2026-11-21: "when we click the job, we should get an instant fetch of the description, there
    should be no waiting to open a job, not on the job board, and not on applied or bookmarked either". Each
    page asks for the texts of the jobs it lists as soon as it has the list, in one request. Here that request
    is let through and every later one for a job's text is refused: a job that still opens with its text had
    it before it was opened. Each page is loaded afresh, so each is shown to read ahead for itself."""
    base, _, _ = site
    text = "Python, Postgres, on call one week in six."

    def texts(response) -> bool:
        return _path(response.url) == "/jobs/descriptions"

    def refuse_more(page) -> None:
        page.route(lambda url: _path(url) == "/jobs/descriptions" or _path(url).endswith("/description"),
                   lambda route: route.abort())

    with sync_api.sync_playwright() as playwright:
        browser, _, page = _someone(playwright, site, capsys)
        _card(page, TITLES[0]).get_by_role("button", name="Save for later").click()
        _mark_applied(page, _card(page, TITLES[1]))

        for place, title in (("", TITLES[0]), ("bookmarks", TITLES[0]), ("applied", TITLES[1])):
            page.unroute_all()
            page.goto(f"{base}/#/{place}")
            with page.expect_response(texts):
                page.reload()
            refuse_more(page)
            page.locator("article.job-card").get_by_role("button", name=title, exact=True).click()
            view = page.get_by_role("dialog", name=title)
            expect(view.locator(".description")).to_contain_text(text)
            expect(view.get_by_text("Loading the whole job…")).to_have_count(0)
            view.get_by_role("button", name="Close").click()
        browser.close()


def test_every_page_has_an_address_without_a_hash_and_an_old_address_still_lands_on_it(site, capsys):
    """Owner, 2026-11-21: "instead of /#/ we can add something that is more appropriate like /jobs or
    /applied". A link goes to `/applied`; that address opened by itself, or loaded again, is that page, though
    the same words are where the page's own data is read from; and an address from before, in an email or a
    bookmark, lands on the page it meant: `/alerts` too, Notifications' until 2026-12-23 (owner: "ideally we
    would add /notifications instead of alerts, and make sure that works"), as a bell line kept since links
    it."""
    base, _, _ = site
    places = {"Applied": "/applied", "Map": "/map", "My search": "/words", "Notifications": "/notifications",
              "My documents": "/documents", "Settings": "/settings", "Jobs": "/jobs"}
    with sync_api.sync_playwright() as playwright:
        browser, _, page = _someone(playwright, site, capsys)
        menu = page.locator(".menu")
        here = menu.locator("a[aria-current=page]")
        asks = "fetch(location.pathname).then((answer) => answer.headers.get('content-type'))"

        for name, address in places.items():
            if address == "/settings":  # in the account's menu, at the foot (owner, 2026-12-11)
                menu.get_by_role("button", name="Account").click()
            menu.locator(".place, .account-row", has_text=name).click()
            expect(here).to_have_attribute("href", address)
            assert urlparse(page.url).path == address and "#" not in page.url, page.url
            page.reload()
            expect(here).to_have_attribute("href", address)
            if address in ("/applied", "/map", "/notifications", "/documents"):
                assert page.evaluate(asks) == "application/json", "the page's own code is given the data"

        for old, address in (("/#/applied", "/applied"), ("/#/feed?job=1", "/jobs?job=1"),
                             ("/#/alerts?alert=1", "/notifications?alert=1"), ("/alerts", "/notifications"),
                             ("/alerts?alert=1", "/notifications?alert=1")):
            page.goto("about:blank")
            page.goto(f"{base}{old}")
            page.wait_for_function("(to) => location.pathname + location.search === to", arg=address)
            expect(here).to_have_attribute("href", address.split("?")[0])
        browser.close()


def test_the_map_opens_on_the_world_and_goes_in_to_a_continent_and_a_country_and_its_filters_narrow_it(
        site, db, capsys):
    """The map (owner, 2026-12-05): the world drawn from its outlines, every job counted and listed as it
    opens, and a tap in to a continent and then a country, the list following (owner, 2026-12-07: "where we
    select continents first, and then those jobs appear, and then select countries after"), the places a tap
    goes into lit round their edges ("users probably can't percieve or know its interactable"); a search
    narrowing them, a job opened with a Jobs page's buttons, the person's own words narrowing it and taken off
    again ("by default it just shows the corpus"), and the crumbs out to the whole world. Drawn, with nothing
    on it moving, it asks the browser for no more frames: it drew every frame whatever, most of a phone's main
    thread (2026-12-06)."""
    from libs.db import insert, now
    from libs.db.models import CorpusJob

    base, _, _ = site
    for title, country, city in (("Welder", "FR", "Paris"), ("Night Nurse", "US", "New York")):
        insert(db, CorpusJob(url=f"https://jobs.example.com/{uuid.uuid4()}", source="test", title=title,
                             company="Acme", country=country, city=city, language="en", first_seen_at=now(),
                             described_at=now(), description=f"{title}."))
    with sync_api.sync_playwright() as playwright:
        browser, _, page = _someone(playwright, site, capsys)
        page.add_init_script("""{
            const ask = requestAnimationFrame.bind(window), drop = cancelAnimationFrame.bind(window);
            const waiting = window.__waiting = new Set();
            window.requestAnimationFrame = (run) => {
                const id = ask((now) => { waiting.delete(id); run(now); });
                waiting.add(id);
                return id;
            };
            window.cancelAnimationFrame = (id) => { waiting.delete(id); drop(id); };
        }""")
        page.goto(f"{base}/map")
        world = page.get_by_role("region", name="The world")
        expect(world.locator(".map-job")).to_have_count(len(TITLES) + 2)
        expect(page.locator(".map-total strong")).to_have_text(str(len(TITLES) + 2))
        # The outlines came as the map's data, not as the page, and were drawn; the continents with jobs lit.
        page.wait_for_function(MAP_DRAWN, arg=".intel-map canvas")
        page.wait_for_function(MAP_DRAWN, arg=".intel-map .map-edges")
        page.wait_for_function("() => window.__waiting.size === 0", polling=100, timeout=5000)

        page.get_by_label("Pick a continent").select_option("EU")
        expect(page.get_by_role("region", name="Europe").locator(".map-job")).to_have_count(len(TITLES) + 1)
        page.get_by_label("Pick a country").select_option("DE")
        germany = page.get_by_role("region", name="Germany")
        listed = germany.locator(".map-job strong")
        expect(listed).to_have_count(len(TITLES))

        page.get_by_label("Job title or town").fill("nurse")
        expect(listed).to_have_text(["Registered Nurse"])
        germany.get_by_role("button", name=re.compile("^Registered Nurse")).click()
        apply = page.get_by_role("link", name=re.compile("^Apply on"))
        expect(apply).to_have_attribute("href", re.compile("/2$"))
        # The buttons a Jobs page's job has opened (owner, 2026-12-07: "the same buttons on the map ... with
        # cv or cover making or skip or applied"): skipped and taken back, then applied to, it leaves the
        # list.
        opened = page.get_by_role("dialog")
        for name in ("Make my CV", "Make my cover letter", "I applied"):
            expect(opened.get_by_role("button", name=name)).to_be_visible()
        opened.get_by_role("button", name="Skip").click()
        opened.get_by_role("button", name="Undo").click()
        opened.get_by_role("button", name="I applied").click()
        expect(opened.get_by_role("button", name="Undo")).to_be_visible()
        page.keyboard.press("Escape")
        expect(listed).to_have_count(0)
        page.get_by_label("Job title or town").fill("")

        # Their own words, under "More filters" as on the Jobs page: the two backend jobs their CV's title
        # found, and every job again once taken off.
        expect(listed).to_have_count(len(TITLES) - 1)
        page.get_by_role("button", name="Filters").click()
        page.get_by_role("button", name="More filters").click()
        page.get_by_role("switch", name="Any of my words").check()
        page.keyboard.press("Escape")
        expect(listed).to_have_count(2)
        assert sorted(listed.all_inner_texts()) == ["Backend Engineer", "Senior Backend Engineer"]
        page.get_by_role("button", name=re.compile("^Take off")).click()
        expect(listed).to_have_count(len(TITLES) - 1)

        page.get_by_role("button", name="World").click()
        expect(world.locator(".map-job")).to_have_count(len(TITLES) + 1)
        _finds_a_town(page)
        browser.close()


# Whether anything is on a layer of the map, whoever painted it.
MAP_DRAWN = """(selector) => {
    const map = document.querySelector(selector);
    if (!map?.width) return false;
    const sheet = Object.assign(document.createElement("canvas"), { width: 300, height: 150 });
    const seen = sheet.getContext("2d");
    seen.drawImage(map, 0, 0, 300, 150);
    return seen.getImageData(0, 0, 300, 150).data.some((value, at) => at % 4 === 3 && value);
}"""


def test_the_map_moves_with_a_finger_without_waiting_for_a_painting_and_goes_on_after_a_flick(site, capsys):
    """Owner, 2026-12-30: "optimize the speed and smoothness of the map on all the devices". With every town
    of production on it a painting was three quarters of a second of a slowed phone's page, and a drag was
    one after another. The painter held up for good here, so no new painting comes: the map drawn goes with
    the finger all the same, still covering the whole board, and carries on after the finger as a phone's
    own lists do. And a map whose painter never comes, as after a deploy, is drawn by the page."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        context = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
        page = context.new_page()
        _sign_up(page, base, email, capsys)
        _onboard(page)
        page.add_init_script("""{
            sessionStorage.setItem("install-later", "1");
            const tell = Worker.prototype.postMessage;
            Worker.prototype.postMessage = function (...told) { if (!window.__held) tell.apply(this, told); };
        }""")
        page.goto(f"{base}/map")
        page.wait_for_function(MAP_DRAWN, arg=".intel-map canvas")
        page.wait_for_function(MAP_DRAWN, arg=".intel-map .map-edges")
        page.get_by_label("Pick a continent").select_option("EU")
        expect(page.get_by_role("region", name="Europe")).to_be_attached()
        left = "() => document.querySelector('.intel-map canvas').getBoundingClientRect().left"
        # Still, and painted where it is: the same place twice, a while apart.
        page.wait_for_function(f"""() => {{
            const [now, at] = [performance.now(), ({left})()];
            if (window.__at?.left !== at) window.__at = {{ left: at, since: now }};
            return now - window.__at.since > 800;
        }}""")
        before = page.evaluate(left)
        page.evaluate("window.__held = true")
        cdp = context.new_cdp_session(page)
        finger = {"x": 300, "y": 300}
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [finger]})
        for step in range(1, 11):
            cdp.send("Input.dispatchTouchEvent",
                     {"type": "touchMove", "touchPoints": [{**finger, "x": finger["x"] - 12 * step}]})
        page.wait_for_function(f"(before) => Math.abs(({left})() - before + 120) < 2", arg=before)
        assert page.evaluate("""() => {
            const [map, board] = ["canvas", ""].map((part) =>
                document.querySelector(`.intel-map ${part}`.trim()).getBoundingClientRect());
            return map.left <= board.left && map.right >= board.right && map.top <= board.top
                && map.bottom >= board.bottom;
        }"""), "the board shows past the map's edge under a finger"
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        page.wait_for_function(f"(before) => ({left})() < before - 150", arg=before)

        alone = context.new_page()
        alone.route("**/painter.worker*", lambda route: route.abort())
        alone.goto(f"{base}/map")
        alone.wait_for_function(MAP_DRAWN, arg=".intel-map canvas")
        browser.close()


def _finds_a_town(page) -> None:
    """A town found by its name (owner, 2026-12-10: "search for their home town or city on the map ... make
    sure it comes up"), offered as a part of it is typed: picked, the map lists its jobs alone."""
    search = page.get_by_label("Job title or town")
    search.fill("pari")
    towns = page.get_by_role("list", name="Towns")
    towns.get_by_role("button", name=re.compile(r"^Paris\b.*France")).click()
    expect(page.get_by_role("region", name="Paris").locator(".map-job strong")).to_have_text(["Welder"])
    expect(search).to_have_value("")

    # And by the step between a country and a town, its region (owner, 2026-12-10: "do the county step in the
    # list"), each listing its own jobs.
    from libs.corpus import worldmap

    code = worldmap.region_of("FR", "Paris")
    crumbs = page.get_by_role("navigation", name="Where on the map")
    crumbs.get_by_role("button", name=re.compile(r"^\W*France$")).click()
    page.get_by_label("Pick a region").select_option(code)
    region = page.get_by_role("region", name=worldmap.regions("FR")[code].names[0])
    expect(region.locator(".map-job strong")).to_have_text(["Welder"])
    page.get_by_label("Pick a town").select_option("Paris")
    expect(page.get_by_role("region", name="Paris").locator(".map-job strong")).to_have_text(["Welder"])


def test_the_token_in_an_emailed_link_is_never_part_of_a_request(site, capsys):
    """The link in a confirmation email is `/verify#token=…`: what follows the `#` stays in the browser, so
    the token is in no address a server is asked for, and so in no log on the way. It is sent once, in the
    body of the request that spends it. And a link emailed before the addresses changed still confirms."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_page(**STILL)
        asked: list[str] = []
        page.on("request", lambda request: asked.append(request.url))
        page.goto(f"{base}/signup")
        _fill_sign_up(page, email)
        link = _emailed(capsys, "verify")
        token = parse_qs(urlsplit(link).fragment)["token"][0]

        page.goto(link)
        expect(page.get_by_role("heading", name="Choose your plan")).to_be_visible()
        assert asked and not [url for url in asked if token in url]

        other = browser.new_context(**STILL).new_page()
        other.goto(f"{base}/signup")
        _fill_sign_up(other, f"sam.{uuid.uuid4().hex[:8]}@example.com")
        new = urlsplit(_emailed(capsys, "verify"))
        other.goto(f"{base}/#/verify?{new.fragment}")
        expect(other.get_by_role("heading", name="Choose your plan")).to_be_visible()
        browser.close()


def test_the_landing_page_is_a_file_a_visitor_is_sent_at_once_and_its_map_asks_for_no_job(site, capsys):
    """The landing page came in the one file everybody downloads (owner, 2026-11-21: "we can make the landing
    page its own file"). A visitor's browser asks for it from the page itself, before the site's script has
    run, so it costs no round trip (measured: 3.04 s either way on a slow connection); somebody signed in is
    never sent it. Its map is a picture (owner, 2026-12-06: "not including the backend jobs being displayed"):
    drawn from the outlines, it asks for no job and no count, which it did for every visitor. Risen, lights
    land on it named by a job anybody might do (owner, 2026-12-07: "we see the actual job title as well, just
    a general title is enough"), still asking for none. Every light with its title, gone with it: a light
    landed with none, or a title stayed on after its light had gone (owner, 2026-12-07: "we should have dots
    with jobs appearing that's it")."""
    base, _, _ = site

    def scripts(page) -> list[str]:
        asked: list[str] = []
        page.on("request", lambda request: asked.append(_path(request.url)))
        return asked

    with sync_api.sync_playwright() as playwright:
        browser, _, member = _someone(playwright, site, capsys)
        asked = scripts(member)
        member.reload()
        expect(member.get_by_role("heading", name="2 jobs match your keywords")).to_be_visible()
        assert [path for path in asked if path.endswith(".js")], "the premise: the site's script was asked"
        assert not [path for path in asked if "/assets/Landing-" in path]

        # With motion allowed: the lights land only then.
        visitor = browser.new_context().new_page()
        asked = scripts(visitor)
        visitor.goto(base)
        expect(visitor.locator(".landing")).to_be_visible()
        named = visitor.locator('meta[name="landing"]').get_attribute("content")
        assert named and asked.index(named) < asked.index("/dashboard"), "asked before the site's script ran"
        assert asked.count(named) == 1
        expect(visitor.locator(".lp-board .intel-map")).to_be_attached()
        assert "/map/world" in asked, "the premise: the map's outlines were asked for"
        visitor.evaluate("scrollTo(0, document.getElementById('map').offsetTop + innerHeight * 0.9)")
        expect(visitor.locator(".lp-board .map-words span").first).not_to_be_empty()
        visitor.wait_for_function(LIGHTS, timeout=15_000)
        assert visitor.evaluate("window.lights") == {"landed": 4, "bare": 0, "orphaned": 0}
        assert not {"/map", "/map/pings"} & set(asked)
        browser.close()


def test_see_it_working_shows_a_visitor_real_jobs_as_they_come_in_and_the_ones_they_type(site, db):
    """The landing page's See it working, the real thing (owner, 2026-12-25: "has to show it working in real
    time or do something more useful"): a visitor with no account sees the site's own jobs, types a job and
    sees those with how many there are, and one that comes in while they look lands in the list by itself. A
    job tapped is the way to sign up. Before it was scrolled to, nothing was asked for it."""
    from libs.db.models import CorpusJob

    base, _, _ = site
    # As their sites say it: the jobs coming in are the newest posted.
    posted = datetime.now(UTC) - timedelta(minutes=5)
    db[CorpusJob.COLLECTION].update_many({}, {"$set": {"posted_at": posted}})
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_context(**STILL, viewport={"width": 390, "height": 844}).new_page()
        page.clock.install()
        asked: list[str] = []
        page.on("request", lambda request: asked.append(_path(request.url)))
        page.goto(base)
        expect(page.locator(".landing")).to_be_visible()
        assert "/jobs/live" not in asked

        page.goto(f"{base}/demo")
        rows = page.locator("#live li:not([aria-hidden]) a")
        expect(rows).to_have_count(len(TITLES))
        page.get_by_role("searchbox").fill(TITLES[2])
        page.get_by_role("searchbox").press("Enter")
        expect(rows).to_have_count(1)
        expect(rows).to_contain_text(TITLES[2])
        expect(page.locator("#live [role=status] strong")).to_have_text("1")

        new = f"{TITLES[2]} at night"
        _jobs(db, uuid.uuid4().hex[:8], [new])
        for _ in range(40):
            if rows.count() == 2:
                break
            page.clock.fast_forward(5_000)
            page.wait_for_load_state("networkidle")
        expect(rows.filter(has_text=new)).to_be_visible()
        rows.first.click()
        expect(page).to_have_url(f"{base}/signup")
        browser.close()


# The landing map's lights watched until four have landed and one of them has gone: one with no title as it
# lands (`bare`), or a title still showing once its light has gone out (`orphaned`).
LIGHTS = """() => {
  const seen = (window.lights ??= {landed: 0, bare: 0, orphaned: 0});
  const shown = (element) => +getComputedStyle(element).opacity;
  for (const light of document.querySelectorAll('.lp-board .map-new.on')) {
    const words = light.querySelector('.map-words');
    if (!light.dataset.seen && seen.landed < 4) {
      light.dataset.seen = 'yes';
      seen.landed++;
      if (!words) seen.bare++;
    }
    const out = words && shown(words) > 0.5 && shown(light.querySelector('b')) < 0.1;
    if (light.dataset.seen === 'yes' && out) {
      light.dataset.seen = 'orphaned';
      seen.orphaned++;
    }
  }
  return seen.landed === 4 && document.querySelectorAll('.lp-board .map-new[data-seen]').length < 4;
}"""


def test_more_saved_jobs_than_a_page_say_how_many_and_show_more_brings_the_rest(site, db, capsys):
    """Saved (Bookmarks until 2026-12-04) drew the first hundred it was sent and counted those: with more, the
    heading said a smaller number and nothing led to the others. It says how many there are, shows a page as
    Jobs does, and "Show more jobs" brings the rest, each once, and then is gone. One skipped is one fewer in
    the heading."""
    from libs.db.models import User
    from libs.db.models.tenant import record_state
    from services.api.dashboard_routes import FEED_PAGE

    _, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser, _, page = _someone(playwright, site, capsys)
        user_id = db[User.COLLECTION].find_one({"email": email})["_id"]
        kept = _jobs(db, uuid.uuid4().hex[:8], [f"Bookkeeper {n}" for n in range(FEED_PAGE + 2)])
        for n, job_id in enumerate(kept.values()):
            record_state(db, user_id, job_id, bookmarked_at=datetime.now(UTC) - timedelta(minutes=n))

        page.locator(".menu").get_by_role("link", name="Saved").click()
        expect(page.get_by_role("heading", name=f"{FEED_PAGE + 2} saved jobs")).to_be_visible()
        expect(page.locator("article.job-card")).to_have_count(FEED_PAGE)
        _skip(page, "Bookkeeper 0")
        expect(page.get_by_role("heading", name=f"{FEED_PAGE + 1} saved jobs")).to_be_visible()

        page.get_by_role("button", name="Show more jobs").click()
        expect(page.locator("article.job-card:not(.gone)")).to_have_count(FEED_PAGE + 1)
        titles = page.locator("article.job-card button.title").all_inner_texts()
        assert len(set(titles)) == len(titles) == FEED_PAGE + 1, "each once, the skipped one not among them"
        expect(page.get_by_role("button", name="Show more jobs")).to_have_count(0)
        expect(page.get_by_role("heading", name=f"{FEED_PAGE + 1} saved jobs")).to_be_visible()
        browser.close()


def test_the_site_is_drawn_in_the_devices_own_letters_and_asks_for_no_font(site):
    """Everything, titles too, is in the device's own letters: Sora for titles and a typewriter face for
    small labels read as hard to read (owner, 2026-12-07), and a font asked for drew the words twice, in
    another font first (layout shift 0.021 on a slow connection, 2026-11-21). The page asks for no font, and
    a title is set in the same letters as the text under it."""
    base, _, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_page(**STILL)
        asked: list[str] = []
        page.on("request", lambda request: asked.append(_path(request.url)))
        page.goto(base)
        expect(page.locator(".landing .hero-title")).to_be_visible()
        page.evaluate("() => document.fonts.ready")

        assert [path for path in asked if path.endswith((".woff2", ".woff", ".ttf"))] == []
        faces = page.evaluate("""() => [document.querySelector('.landing .hero-title'), document.body]
            .map((element) => getComputedStyle(element).fontFamily)""")
        assert faces[0] == faces[1], faces
        browser.close()


def test_a_sign_up_refused_by_something_other_than_the_site_says_so_and_what_to_do(site):
    """An answer that is not the server's own, such as Cloudflare's, carries no message of ours, and the form
    showed the status's words: none at all over HTTP/2 and 3, as Safari reaches the site. Its button stopped,
    nothing was said, and no email came (2026-11-22: iPhone Safari users, whose requests come through iCloud
    Private Relay). A check Cloudflare wants the browser to pass says to reload, where a page load can pass
    it; anything else says what went wrong, with its code; and the same form then signs up as ever."""
    base, email, _ = site

    def answered(status: int, headers: dict):
        def answer(route) -> None:
            route.fulfill(status=status, headers=headers, content_type="text/html",
                          body="<!DOCTYPE html><title>Just a moment...</title>")
        return answer

    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_page(**STILL)
        page.goto(f"{base}/signup")
        page.get_by_label("Email").fill(email)
        page.get_by_label(re.compile(r"^Password")).fill(PASSWORD)
        page.get_by_label("Confirm password").fill(PASSWORD)
        page.get_by_label(re.compile(r"^I agree to the Terms, including the limits on our liability")).check()
        create = page.get_by_role("button", name="Create account")

        page.route("**/auth/signup", answered(403, {"cf-mitigated": "challenge"}))
        create.click()
        expect(page.locator("p.error")).to_have_text(
            "The site needs to check this browser first. Reload the page, then try again.")

        page.unroute("**/auth/signup")
        page.route("**/auth/signup", answered(502, {}))
        create.click()
        expect(page.locator("p.error")).to_have_text(
            "Something went wrong (error 502). Reload the page and try again.")

        page.unroute("**/auth/signup")
        create.click()
        expect(page.get_by_role("heading", name="Check your email")).to_be_visible()
        browser.close()


def test_a_refused_password_says_why_and_a_spent_link_offers_the_way_in(site):
    """The password rules answer with what is wrong (`{"password": [...]}`), which the sign-up form could not
    say: nothing showed, the button stopped, and the live log had eight refused sign-ups in an evening, each
    with no email to wait for (2026-11-22). And a link opened after the address was confirmed is spent, so its
    page offers signing in, where it offered only another link."""
    base, email, _ = site
    with sync_api.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=CHROME, headless=True)
        page = browser.new_page(**STILL)
        page.goto(f"{base}/signup")
        # Under 20 characters with the address's own name in it, which the rules refuse.
        _fill_password_and_terms(page, email, email.split("@")[0] + "1")
        page.get_by_role("button", name="Create account").click()
        expect(page.locator("p.error")).to_have_text("Password must not contain your email address.")

        page.goto(f"{base}/verify#token=spent")
        expect(page.get_by_role("heading", name="That link did not work")).to_be_visible()
        page.get_by_role("link", name="Sign in").click()
        expect(page).to_have_url(f"{base}/signin")
        browser.close()


def _fill_password_and_terms(page, email: str, password: str) -> None:
    page.get_by_label("Email").fill(email)
    page.get_by_label(re.compile(r"^Password")).fill(password)
    page.get_by_label("Confirm password").fill(password)
    page.get_by_label(re.compile(r"^I agree to the Terms, including the limits on our liability")).check()
