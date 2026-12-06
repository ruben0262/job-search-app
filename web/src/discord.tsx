/** Discord in the app (owner, 2026-11-19: "a solid way to make sure people do not miss the fact that there is a
 * discord on the app ... link their discord first through the app, and then they can join the group after, so we
 * can assign proper roles for them"). Two steps, in order: link, on Discord's own page (`discord_routes.py`), so
 * RoleLogic, the bot in the server, gives the account their plan's role; then join. Discord is a row of the menu on
 * every page with the steps behind it (`menu.tsx`), and the Help page holds them too, where Discord's page sends
 * people back to. */
import { api, type Schema } from "./api";
import { t } from "./i18n";
import { useKept } from "./kept";
import { SocialMark, useSocials } from "./socials";
import { toast } from "./toast";
import { Error, Sheet, useAction } from "./ui";

type Link = Schema<"DiscordLink">;

/** What Help and the menu's sheet read, as `kept.ts` keeps it. */
export const DISCORD = "/discord";

/** Back from Discord's page: how it went (`discord_routes._back`), said once, and taken off the address so a
 * reload says nothing. */
export function sayBackFromDiscord(): void {
  const said = new URLSearchParams(window.location.search).get("discord");
  if (!said) return;
  window.history.replaceState(null, "", window.location.pathname + window.location.hash);
  if (t.discord.back[said]) toast({ text: t.discord.back[said] });
}

/** Link, then join: the next one to do is the main button. Where linking is not set up here, joining alone. */
export function DiscordSteps() {
  const { data: link, reload } = useKept<Link>(DISCORD);
  const discord = useSocials().find((social) => social.network === "discord");
  const start = useAction(async () => {
    window.location.assign((await api.post<Schema<"LinkPage">>(`${DISCORD}/link`)).url);
  });
  const unlink = useAction(async () => {
    await api.del(DISCORD);
    await reload();
  });
  if (!link || !discord) return null;
  const linked = link.name !== null;
  const join = (
    <a className={`button ${linked || !link.available ? "main" : "secondary"}`} href={discord.url}
       target="_blank" rel="noreferrer">
      {discord.join}
    </a>
  );
  if (!link.available) return join;
  return (
    <>
      <ol className="steps">
        <li className={linked ? "done" : undefined}>
          <span className="step-number" aria-hidden="true">1</span>
          <div>
            <strong>{linked ? t.discord.linkedAs(link.name ?? "") : t.discord.link}</strong>
            {linked ? (
              <p className="small muted">
                {t.discord.roleWaiting}{" "}
                <button type="button" className="secondary small" disabled={unlink.busy}
                        onClick={() => void unlink.run()}>{t.discord.unlink}</button>
              </p>
            ) : (
              <>
                <p className="small muted">{t.discord.soItKnows}</p>
                <button type="button" className="main" disabled={start.busy} onClick={() => void start.run()}>
                  <SocialMark social={discord} />{t.discord.linkMine}
                </button>
              </>
            )}
          </div>
        </li>
        <li>
          <span className="step-number" aria-hidden="true">2</span>
          <div>
            <strong>{t.discord.join}</strong>
            <p className="small muted">{t.discord.hello}</p>
            {join}
          </div>
        </li>
      </ol>
      <Error>{start.error ?? unlink.error}</Error>
    </>
  );
}

/** Discord's steps over the page, from the menu: a row at its foot on a tablet or a laptop, and in More on a phone
 * (owner, 2026-12-03: out of the row of circles up top). */
export function DiscordSheet({ onClose }: { onClose: () => void }) {
  return (
    <Sheet title={t.help.discord} onClose={onClose}>
      <p className="discord-why">{t.discord.why}</p>
      <DiscordSteps />
    </Sheet>
  );
}
