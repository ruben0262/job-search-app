# The server: a Proxmox VM, from nothing to the site answering

One virtual machine on the Proxmox host runs the whole platform as separate Docker containers, one per
part, so any part can be rebuilt or restarted while the rest keep running. The database is MongoDB
Atlas, off this machine, and the only way in is a Cloudflare Tunnel: the VM opens no port to the
internet. Day-to-day running is in [`README.md`](README.md).

## What it needs

Each container has a ceiling on memory and CPU in [`compose.yml`](compose.yml). A ceiling is a limit,
not a reservation; what each one actually uses was measured on 2026-11-03 where it matters:

| Container | Runs | Memory ceiling | Measured | CPU ceiling |
|---|---|---|---|---|
| `api` (site and API) | always | 1 GB | 324 MB: 4 workers, after 240 requests | 2 |
| `docgen` (CVs, with Chrome) | always | 1.5 GB | 560 MB at its peak over 10 CVs | 2 |
| `render` (people's changes to their CVs, with Chrome), two of it | always | 1 GB each | 700 MB each after 288 prints, on a laptop (2026-12-09) | 1 each |
| `notifier` (alerts) | always | 512 MB | | 1 |
| `oauthbroker` (Claude sign-in) | always | 512 MB | | 1 |
| `cloudflared` (the tunnel) | always | 256 MB | | |
| `harvester` | every 15 minutes, for up to 14 | 1 GB | | 2 |
| `describer` (LinkedIn's job texts) | always | 512 MB | | 1 |
| `seed-ats` | when the company list changes | 512 MB | | 1 |

The always-on ceilings add up to 6.3 GB, 7.3 GB while a harvest runs; the four measured above use about
2.3 GB between them. Building the images takes about another 1.5 GB for a few minutes (the site's `npm`
build, Chrome's packages).

**The VM: 4 vCPU, 8 GB RAM, 4 GB swap, 64 GB disk.** That leaves room for a build during a harvest
without swapping. On 2 vCPU and 4 GB it ran before the two `render` workers were added (2026-12-09), with
a deploy during a harvest leaning on the swap; they take about 1.4 GB between them, so on a machine that
small run one (`replicas: 1` under `render` in `compose.yml`).
The disk holds about 5 GB of images, a build cache that grows until pruned, the logs, and `archive/`:
postings retention removes after 30 days, kept on disk for good (about 5 KB each).

**A VM, not an LXC container.** Docker inside LXC needs nesting, keyctl and, for overlay storage,
AppArmor exceptions, and it breaks in ways a VM does not. **One VM, not one per service.** The
containers already keep each part apart (its own image, its own limits, restarted alone), and
separate VMs would add a network between them, an image registry, and an operating system each to
keep up to date: more moving parts for the same result (CLAUDE.md §6).

## 1. The VM

In Proxmox, with the [Ubuntu Server 24.04 LTS](https://ubuntu.com/download/server) ISO uploaded to a
storage:

- **General:** a name, e.g. `mahoraga`. Tick *Start at boot*.
- **System:** machine `q35`, SCSI controller *VirtIO SCSI single*, tick *Qemu Agent*.
- **Disks:** 64 GB, bus *SCSI*, tick *Discard* and *IO thread*, and *SSD emulation* on SSD storage.
- **CPU:** 1 socket, 4 cores, type `host`.
- **Memory:** 8192 MB, *Ballooning* off: the containers' memory limits assume the memory is there.
- **Network:** bridge `vmbr0`, model *VirtIO*.

Install Ubuntu with the OpenSSH server, and an account for yourself (the examples say `ops`). Give
the VM a fixed address on your network (a DHCP reservation in the router is simplest).

**`sudo`** is for the few things only root may do: installing packages and Docker, joining the
`docker` group, the swap, and installing the timers. Ubuntu Server has it. Debian leaves it out when
root is given a password at install, and Proxmox's container templates log in as root without it.
There, once, as root: `apt install -y sudo && usermod -aG sudo ops`, then log in again as `ops`.
`deploy.sh` and `compose.sh` never need it: they need the `docker` group, below.

Then, on it:

```bash
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y qemu-guest-agent git python3-venv
sudo systemctl enable --now qemu-guest-agent
sudo timedatectl set-timezone Europe/Budapest      # yours: the nightly backup runs at 03:20 local

# 4 GB of swap (the installer's is often smaller)
sudo swapoff -a && sudo rm -f /swap.img
sudo fallocate -l 4G /swap.img && sudo chmod 600 /swap.img && sudo mkswap /swap.img && sudo swapon /swap.img
grep -q '^/swap.img' /etc/fstab || echo '/swap.img none swap sw 0 0' | sudo tee -a /etc/fstab
```

**Back the VM up from Proxmox:** Datacenter → Backup → Add, this VM, daily, mode *Snapshot*, to a
Proxmox Backup Server or a NAS. That keeps `certificates/server.env`, `archive/` and the nightly
database dumps, which all live on this disk. Atlas's free tier keeps no backups of its own, so the
nightly dump is the database's only one.

## 2. Docker

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"            # then log out and back in, so `docker` works without sudo

# Keep each container's console log bounded: the default grows until the disk is full.
echo '{"log-driver": "json-file", "log-opts": {"max-size": "10m", "max-file": "3"}}' \
  | sudo tee /etc/docker/daemon.json
sudo systemctl restart docker
docker compose version
```

## 3. The code

The repository is private, so the VM reads it with a deploy key: read-only, and for this repository
only.

```bash
ssh-keygen -t ed25519 -N "" -C "mahoraga-server" -f ~/.ssh/github_deploy
cat ~/.ssh/github_deploy.pub
```

GitHub → the `job-search-app` repository → Settings → Deploy keys → *Add deploy key*: paste it, and leave
*Allow write access* off. Then:

```bash
printf 'Host github.com\n  IdentityFile ~/.ssh/github_deploy\n  IdentitiesOnly yes\n' >> ~/.ssh/config
git clone git@github.com:OWNER/job-search-app.git ~/job-search-app   # OWNER: the account that holds it
cd ~/job-search-app

# For the scripts that run on the VM itself: the health check, the backup, the account tools.
python3 -m venv .venv && .venv/bin/pip install -r services/api/requirements.txt
```

That `.venv` needs **Python 3.12 or newer**, as the code is written for it: `python3 --version`.
Ubuntu 24.04's is 3.12. Debian 12's is 3.11, and there `uv` fetches a 3.12 instead:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh && . ~/.local/bin/env
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r services/api/requirements.txt
```

## 4. The settings: `certificates/server.env`

The server's settings and secrets live in `certificates/`, as your laptop's `dev.env` does: never in
`deploy/`, and never in git. Everything on the server reads this one file: `deploy/compose.sh`, which
every compose command goes through, and the health and backup timers.

```bash
mkdir -p certificates && chmod 700 certificates
cp deploy/server.env.example certificates/server.env && chmod 600 certificates/server.env
nano certificates/server.env
```

Each setting says in the file what it is and how to make it. In short:

| Setting | What to put |
|---|---|
| `MONGODB_URI` | The Atlas address from your laptop's `certificates/mongodb.env`, in single quotes |
| `MONGODB_DB` | `mahoraga` |
| `SECRETS_KEK` | A new one: `.venv/bin/python -c "from libs.secrets import generate_key; print('k0:' + generate_key())"`. Keep a copy in your password manager too |
| `ACCESS_TOKEN_SECRET` | `python3 -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `PUBLIC_URL` | The address people open the site at (`https://mahoraga.example.com` in these steps): every sign-up, reset and alert link starts with it. The deploy checks it reaches this server (`deploy/reach.sh`) |
| `ADMIN_EMAILS` | Your own address, or several, comma-separated: those accounts are the site's admins |
| `TUNNEL_TOKEN` | Step 6 |
| `SMTP_PASSWORD` | The Zoho mailbox's password (an app password, with 2FA) |
| `HARVEST_PROXY` | If the Proxmox host is on the same network as your proxy (`192.168.50.223`), the same value as on your laptop: LinkedIn then works from here. Otherwise empty, and LinkedIn is skipped |
| `STRIPE_*` | Step 9. Without them nobody can start a membership: everybody is on the free plan, but admins and people given free access |
| the rest | Optional: the platform's AI key, and the Adzuna, Jooble and Findwork keys |

Check it without starting anything: `deploy/compose.sh config --quiet && echo ok` names any required
setting that is missing.

## 5. Atlas

Atlas → Network Access → *Add IP Address*: this server's public address (`curl -s https://ifconfig.me`
on the VM). **A home connection's address can change**, and the day it does the site loses its
database. Ask your provider for a fixed one, or update the entry when it changes. To check from the VM:

```bash
set -a && . certificates/server.env && set +a
.venv/bin/python -c "from libs.db import database; print(database().command('ping'))"   # {'ok': 1.0}
```

## 6. The tunnel, and its token

**Make a new tunnel for this server rather than reusing the old one's token.** Two machines running the
same token are two connectors of one tunnel, and Cloudflare sends each visitor to either of them: half
would reach the old server.

1. Cloudflare → Zero Trust → Networks → Tunnels → *Create a tunnel* → *Cloudflared*, named e.g.
   `mahoraga-proxmox`.
2. Under *Install and run a connector*, choose *Docker*, and copy the long string after `--token`. Put
   it in `certificates/server.env` as `TUNNEL_TOKEN='…'`. Nothing else is needed on the VM: the
   `cloudflared` container is part of the stack.
3. *Public Hostname* → add a **test name** first, e.g. `mahoraga-new.example.com`: type **HTTP**,
   URL **`platform-api:8000`**.
   - That address is the API's name on the containers' own network. Not `localhost`: the tunnel runs
     in a container beside the API, and the API opens no port on the VM.
   - Not `api:8000` either: `compose.yml` explains the name clash it avoids.
   `PUBLIC_URL` must be a name this tunnel serves, or the emails' links land nowhere: while you test,
   the test name; after step 4, the real one. Every deploy checks it (`deploy/reach.sh`).
4. Once the test name works (step 7), move the real name, `mahoraga.example.com`:
   - in the **old** tunnel's Public Hostnames, delete it;
   - in the **new** one, add it with the same `HTTP` and `platform-api:8000`. If Cloudflare says a DNS
     record already exists, delete that `CNAME` under DNS first.
   - Set `PUBLIC_URL=https://mahoraga.example.com`, run `deploy/deploy.sh api notifier`, then stop
     the old server's stack and delete the test name.

If a token ever leaks: the tunnel's page → *Refresh token*, put the new one in `server.env`, then
`deploy/compose.sh up -d cloudflared` (it is recreated with the new token).

## 7. Start it

```bash
cd ~/job-search-app
deploy/deploy.sh                 # the first build takes 10–15 minutes
sudo deploy/install-units.sh     # the harvest, health and backup timers
```

`deploy.sh` does everything in order and stops at the first thing that fails:
- builds every image;
- applies the database's schema on Atlas;
- starts each service;
- brings up the tunnel;
- checks each container is running this commit's code;
- starts the company-board seed in the background, the first time (about 15 minutes; its report
  is `logs/seed_ats.log`).

```bash
deploy/compose.sh ps                                     # api, docgen, render (two), notifier, oauthbroker, describer, cloudflared: running
curl -s https://mahoraga-new.example.com/health          # {"status":"ok"}
systemctl list-timers harvester.timer health.timer backup.timer
```

Then sign up on the site with the `ADMIN_EMAILS` address: Admin appears in the bar.

**`deploy.sh` starts the notifier, which messages real people.** On a database that already holds
accounts, their alerts begin at once. To start without them, deploy the rest first, then the
notifier when you mean to:

```bash
deploy/deploy.sh api docgen oauthbroker harvester seed-ats
deploy/deploy.sh notifier
```

## 8. Changing one part without taking the site down

```bash
deploy/deploy.sh docgen        # pulls, rebuilds and restarts docgen alone; the site keeps answering
deploy/deploy.sh notifier api  # any set of them
deploy/compose.sh stop notifier && deploy/compose.sh up -d notifier   # pause and resume alerts
deploy/compose.sh logs -f --tail 100 docgen                         # what one part is saying
```

Restarting one service leaves every other one running. The exception is `api`: it is the site, and
there is one of it, so the site is away for the few seconds the new container takes to start.
Harvesting, alerts and CVs being made carry on meanwhile, and a CV asked for waits in its queue.

To undo a bad change: revert the commit on your laptop, push, then `deploy/deploy.sh <the service>`.

## 9. Stripe: the membership

Seven days free, then £4.99 a month, billed automatically (owner, 2026-11-11). Without one an account is on
the free plan: the whole site, each job a week after members see it, and no CVs, cover letters or alerts
(owner, 2026-11-12). Each new account picks one after its email link, before setting up; the membership's
checkout is Stripe's own, inside the site's page (its embedded checkout), and looks as the account's Branding
says (Dashboard → Settings → Branding: colours, logo, font). Test mode and live mode are
separate worlds: products, prices, customers, webhooks, the portal and keys exist in one only, and a value
from one never works in the other (the API's log says so at start if its two keys are mixed). The sandbox
"mahoraga jobs" is set up and was tested end to end on 2026-11-11 (CHANGELOG); this is the same, once, in
**live** mode.

The live account is Mahoraga's own, shared with no other service (owner, 2026-12-17), so its portal, webhook,
prices and codes are the site's alone.

1. **The prices are made by the site** (2026-12-17): Admin → Subscriptions → *The plans* → each plan's
   *Change price*. A plan with no price yet gets a product of its own at Stripe ("Mahoraga - Member",
   "Mahoraga - Starter") and a recurring monthly price on it, in the currency picked there; after that, every
   new price goes on the plan's own product. Nothing about a price is typed at Stripe or kept in
   `server.env`. Before 2026-12-17 the prices were `STRIPE_PRICE_ID` and `STRIPE_STARTER_PRICE_ID`: the first
   deploy after it moves them into Admin (`python -m libs.db`, the schema step), and the lines can then go
   from `server.env` (the API's log names any still there). Without a Starter price there is no Starter plan.
   What Starter includes, the free trial's length, and the price each plan is shown as reduced from (£29.99,
   £18.99) are set in Admin → Subscriptions too. A crossed-out price must be one people do or will pay, and
   *Change price* refuses a price that is not below it.
2. **The keys.** Switch the Dashboard out of the sandbox first, then open https://dashboard.stripe.com/apikeys.
   The *publishable key* shown there (`pk_live_…`) is `STRIPE_PUBLISHABLE_KEY`. For `STRIPE_SECRET_KEY`, make a key
   that can do what the site does and nothing more (it starts `rk_live_`):

   1. *Create secret key*. On *Assign permissions to your key* pick custom permissions, **not** full access.
   2. *Key name*: `Mahoraga site`.
   3. Every permission starts at *None*. Set these eleven and leave all the others at None (*Write* includes Read):

      | Permission | Set to | What the site does with it |
      |---|---|---|
      | Customers | Write | one for each person who pays; deleted with their account |
      | Subscriptions | Write | reads each plan, free access on and off, *Stay on Member* |
      | Checkout Sessions | Write | the payment form |
      | Customer portal | Write | card, switching, cancelling; *Set it as the Terms say* |
      | Invoices | Write | free access voids what is owed; an affiliate's statement |
      | Prices | Write | *Change price* |
      | Products | Write | a plan's first price |
      | Coupons | Write | Admin → Codes |
      | Promotion codes | Write | Admin → Codes, and a partner's link |
      | Charges and Refunds | Read | a refunded payment earns no commission |
      | Disputes | Read | a disputed payment earns no commission |

   4. *Create key*, the two-factor code, and copy the key: Stripe shows it once. Paste it straight into
      `certificates/server.env` on the server, never into a chat or an email.
   5. After the deploy that carries it, check it:
      `deploy/compose.sh run --rm --no-deps --entrypoint python api -m services.api.billing_routes`. It asks Stripe
      for each of the eleven and says "The Stripe key may do all the site needs." or names each one missing, with
      Stripe's own word for it. A missing one is added at the same page: the key's ⋯ menu → *Edit key*; the key
      stays the same, so nothing is deployed again. (It then reads every account from Stripe again, which is safe
      at any time.)

   Stripe's list groups these under headings, and may word one a little differently: `plan_write` is Prices and
   `charge_read` is Charges and Refunds, which is why the check gives Stripe's word too.
3. **The webhook.** Developers → Webhooks → *Add endpoint*: `https://mahoraga.example.com/billing/webhook`,
   sending `checkout.session.completed`, `customer.subscription.created`, `.updated`, `.deleted`, `.paused`,
   `.resumed`, `invoice.paid` and `invoice.payment_failed`. Its signing secret (`whsec_…`) is
   `STRIPE_WEBHOOK_SECRET`. Stripe shows each delivery and the answer: 400 is a wrong secret; 503 a moment
   Stripe could not be read back, and it sends it again.
4. **The portal**, where people pay what is owed, change their card, switch plans or cancel: Settings →
   Billing → Customer portal → *Activate*, once, with the redirect link the site's own address. **The rest the
   site sets**, as the Terms say it works (8.8, 9.1): Admin → Subscriptions → *Stripe's portal* → *Set it as
   the Terms say*, once after deploying, and every *Change price* sets it again. Change none of it by hand at
   Stripe: the Terms promise it.
   - **A dearer plan** (Starter to Member) starts at once: its whole price is charged that day, with nothing taken
     off for the month already paid, and a new month starts (owner, 2026-12-17: "straight away, no difference in
     price"). In a free trial the trial ends. A refused card leaves them on the plan they had.
   - **A cheaper plan** (Member to Starter) waits for the end of the month paid for: they stay a member until
     then, and Starter's price is the next one charged. Until that day the upgrade page shows *Stay on Member*,
     which calls it off at the price they had; Stripe's portal has no button for that.
   - **Cancelling** waits for the end of the month too, then the free plan. Nothing is refunded.

   The upgrade page's *Switch to …* opens Stripe's confirm screen for a switch, and *Cancel membership* (there and
   in Settings) the one for cancelling; with switching off (no Starter price) Stripe refuses the first, and the
   API's log says "the subscription update feature in the portal configuration is disabled". The site opens
   this portal for each person already signed in to it (Settings → *Manage membership*, and *Pay now*); the
   login link Stripe shows on that page opens the same portal for somebody arriving from Stripe's emails,
   after a code by email, and the site does not need it.
5. **A payment that fails**: Billing → Revenue recovery → Retries
   (https://dashboard.stripe.com/revenue_recovery/retries): *Smart Retries* within **2 weeks**, and if they all fail
   **Cancel the subscription**. The Terms promise exactly that (8.4, 8.6): somebody who has not paid 14 days after a
   payment was due loses the subscription and the price they joined at. The 14 is `PAY_WITHIN_DAYS` in
   `libs/membership.py` and the site cannot read Stripe's setting, so change both together or neither.
   Meanwhile the account is on the free plan from the moment a payment fails and a member again once it is paid,
   through the portal's *Update payment method*, which pays what is owed with the new card. After a cancellation
   the person starts again from the site's form, without a trial, at the price of the day. Turn on Stripe's emails
   for receipts, failed payments and the **reminder before a trial ends**: Mastercard's rules ask for the terms by
   email on any free trial and a reminder on one longer than seven days; for a trial of seven days or less Stripe
   sends it as it starts.
6. **The currency.** Stripe's Adaptive Pricing shows each person their own currency: from Hungary the form
   says HUF 2,266 with a switch to GBP. Settings → Payments → *Adaptive Pricing* turns that off if everybody
   should pay £4.99.
7. **Cloudflare** must let Stripe through: if Bot Fight Mode or a WAF rule is on, add a rule that skips them
   for the path `/billing/webhook`.
8. Put the **three** values in `certificates/server.env` (the secret key, the publishable key and the
   webhook secret: nothing else of Stripe's), and run `deploy/deploy.sh` with no names: the membership is
   in `libs`, which every service reads (the alerts and the harvest ask it too). **Every account that
   exists then is given free access, once** (`python -m libs.db`, the deploy's schema step); everybody who
   signs up afterwards picks the free plan or Member on the page after the email link, Member starting the
   trial in Stripe's checkout there.
   Then, in Admin → Subscriptions, give each plan its price (*Change price*) and set the portal, sign up as a
   member with a real card of your own and cancel in the portal the same day: nothing is charged until the
   trial ends.

**Changing a price** (owner, 2026-12-17: "Admin does it all"). Admin → Subscriptions → *The plans* → the
plan's *Change price*: the new amount, then *OK* in the box that asks. The site makes the new price at Stripe on
the plan's own product, sets the portal so a switch goes to it, sells it from then on (the landing page, the
sign-up and every new payment form) and archives the old price, which keeps billing everybody on it. Nothing to
restart and nothing to put in `server.env`. A price change for people already paying is never made: both plans
are sold as locked (the cards' "Price locked for life", Terms 8.4).

It refuses, saying why: the price it has; Starter not below Member, or Member not above Starter; a price not
below the plan's crossed-out one (lower that first, beside it); a portal never activated (step 4). If Stripe
fails part-way, nothing is kept and *Change price* again finishes it, making the price only once.

Everybody keeps the price they joined at for as long as they stay. It ends three ways (Terms 8.4): they cancel,
they leave a payment unpaid for 14 days (step 5), or they switch plan, which is to the other plan's price of the
day. Free access keeps it, and so does a switch to Starter called off before it happens. If RoleLogic's Discord
roles are set by price rather than by product, add the new price there too.

Prices made by hand before 2026-12-17, on a product of their own beside the plan's (the old habit: a new
product with the same name for each new price), are still read as the plan they were sold as: every
subscription since 2026-11-16 carries the plan it was sold for (`metadata.plan`), and the API's log says
"neither plan's" when it reads one that way.

**Discount codes** (2026-12-17): Admin → Codes. Each code is made at Stripe by the site: what it takes off, for how
long, on which plans, how often, until when, first-time payers only. People type it in Stripe's payment form.
*End* stops new uses; who used it keeps its discount. A code's text is used once ever.

**An affiliate** (2026-12-17), in this order:

1. Agree their code, its discount, their commission and for how many months, in writing (an email), with a link to
   the Affiliate Terms (`/affiliates`), and have them accept. They need an account on the site; the free plan will do.
2. Admin → Accounts → their page → *Affiliate* on. They now have an Affiliate page in their menu.
3. Admin → Codes → *New code* → *An affiliate hands it out*, and pick their account. The code is also a link,
   `https://mahoraga.example.com/?code=ANNA20`: who signs up through it has the code put in their first payment
   form.
4. Each month: Admin → Codes → *What affiliates are owed*, read from Stripe as it is opened. A payment counts once it
   has stood 30 days with no refund or dispute, so a month is final 30 days after it ends. Pay within 15 days of
   that, then *Mark as paid*, which is what they see.

Their page shows the link, how many signed up and started a plan, and each month's payments, commission, what is
still waiting, what was refunded, and when it was paid. Totals only, never who. Turning *Affiliate* off takes the page
away and stops nothing else: end their code in Admin → Codes as well.

**Once, after deploying the commit that keeps each account's own price** (2026-12-17): run step 2's check, which
also reads every account again. Every account then holds the price it pays (`subscription_price`), which Settings
and Admin's "a month" read; until it is read, Admin says "Not read from Stripe yet". Any "neither plan's" line it logs names a subscription on
a price from an older product, read as Member.

**Moving from test keys to live ones on the server**, if you ever tested there: run, once, after the deploy
with the live keys, `deploy/compose.sh run --rm --no-deps --entrypoint python api -m services.api.billing_routes`.
It reads every account from Stripe again. Live Stripe has no test customer, so an account that "paid" in
test mode is on the free plan, and becomes a member through the real payment form, with its free trial. Then
give each plan its price again in Admin (*Change price*, Member first): a test-mode price is not at the live
account, so each is made anew as the plan's first, in the currency picked, and the portal is set by the second.
Codes are made again too: test mode's are not at the live account.

**On your laptop**, `certificates/stripe.env` holds the sandbox's values (`scripts/dev.sh` reads it). Stripe
cannot reach `localhost`, so the site reads Stripe when you come back from its form or portal, which is
enough to try it. For webhooks too, run the Stripe CLI, `stripe listen --forward-to
localhost:8000/billing/webhook`, whose `whsec_…` is already in that file. With `STRIPE_TEST_SECRET_KEY` and
`STRIPE_PRICE_ID` set (a monthly price in the sandbox, which the test puts in Admin's setting), `pytest
tests/test_billing_stripe.py` re-checks the membership against the sandbox
(after any `stripe` upgrade).

**Who is a member without paying:** admins (`ADMIN_EMAILS` or the switch in Accounts), and anybody given
*Free access* on their page in Admin. Free access holds their own membership, if they have one: Stripe takes
no payment while it is on (each invoice voided, and one already owed voided too), a trial ends without a
charge, and when it is turned off the payments start again from the next one. It can go on and off as often
as needed (`tests/test_billing_stripe.py` runs it on Stripe). Deleting an account deletes its Stripe customer first, which ends its
subscription at once; its payments and invoices stay at Stripe, where a finalised invoice cannot be deleted.

## 10. Archive copy: the archive on another machine

Jobs older than the keep (Admin → Settings) leave the database for `archive/`, one file a day, kept for good.
Admin → Storage copies those files to a Linux machine on your network over SSH, by its button or by itself
every so many days from the nightly backup, and checks every file there against the server's. The files are
compressed (xz) and copied as they are. Nothing of the archive is ever deleted, on the server or there, whether
a copy went through or not; the nightly backup's own full copy in `~/backups` replaces the one before it only
once it is read back and every file in it matches the archive. Once, to set it up:

**Which machine.** Anything that is not this VM's disk: a NAS or a spare PC with Linux, or a container on the
Proxmox host whose storage is a *different physical disk* from this VM's (a second disk or a USB disk added as
storage in Proxmox). A container on the same disk as this VM is lost with it.

**On the machine that keeps the copy** (any Linux box with SSH, `rsync` installed):

```bash
sudo apt install -y rsync openssh-server
sudo adduser --disabled-password --gecos "" mahoraga-copy
sudo mkdir -p /srv/mahoraga-archive && sudo chown mahoraga-copy: /srv/mahoraga-archive
```

**On the server**, the tools the nightly backup copies with (Ubuntu usually has both), then, in the checkout,
a key that signs in to that machine, and the machine's own key, so the copy never talks to anything
pretending to be it. Both stay in `certificates/archive-copy/`, which the API
reads (read only) and the nightly backup reads from the checkout.

```bash
sudo apt install -y rsync openssh-client
mkdir -p certificates/archive-copy
ssh-keygen -t ed25519 -N "" -C mahoraga-archive-copy -f certificates/archive-copy/id_ed25519
ssh-keyscan -p 22 192.168.50.40 > certificates/archive-copy/known_hosts     # the machine's address
chmod 600 certificates/archive-copy/id_ed25519
# Then put the public key in the machine's account, from wherever you can sign in to it:
ssh-copy-id -i certificates/archive-copy/id_ed25519.pub mahoraga-copy@192.168.50.40
```

Then in **Admin → Storage**, set the host (`192.168.50.40`), the user (`mahoraga-copy`), the port (22) and
the folder (`/srv/mahoraga-archive`). The page says whether the machine answers. **Copy now** sends the files
and checks them; **Check the copy** compares every file without sending. Every copy and check is listed with
what it sent and what differed. "Every week" (the default) has the nightly backup copy when seven days have
passed since the last good copy; a night the machine is off is listed as not reached, and the next night tries
again. The day still being written goes with the next copy.
