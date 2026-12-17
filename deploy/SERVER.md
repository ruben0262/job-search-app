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
| `STRIPE_*` | Step 10. Without them nobody can start a membership: everybody is on the free plan, but admins and people given free access |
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

**Which live account.** If your live Stripe account sells other things, either give Mahoraga an account of
its own (the account switcher → *New account*: its own name on card statements, payouts, emails and portal,
and nothing shared, which is what the sandbox is), or add it to the existing one. The site works in both. In
a shared account the portal is shared too, so keep its plan switching off (step 4) or it could offer your
other products; and the webhook also hears about your other customers, which the site answers and ignores.

1. **The price.** Product catalog → *Add product*: "Mahoraga - Tier 1", with a **recurring, monthly**
   price of £4.99. Its id, `price_…`, is `STRIPE_PRICE_ID`. A **one-time** price cannot start a membership
   (the sandbox's first price was one, and a monthly one was added beside it). To change it later, see
   *Changing a price*, below. The free trial's length is the site's: Admin → Settings → *Free trial*.
   **The Starter plan** (2026-11-16) is a second product, "Mahoraga - Starter", with its own recurring
   monthly price of £2.99: its id is `STRIPE_STARTER_PRICE_ID`. Left unset, the site has no Starter plan.
   What Starter includes, and the price each plan is shown as reduced from (£29.99, £18.99), are set in
   Admin → Subscriptions, not at Stripe. A crossed-out price must be one people do or will pay.
2. **The keys.** Developers → API keys: the publishable key (`pk_live_…`) is `STRIPE_PUBLISHABLE_KEY`; for
   `STRIPE_SECRET_KEY` a **restricted key** (`rk_live_…`) with write access to Customers, Checkout Sessions,
   Customer portal, Subscriptions and **Invoices** (free access voids what is owed), and read access to
   Prices. The sandbox's restricted key ran every step of the test, voiding included. Put live keys straight into `certificates/server.env` on the server, never
   in a chat or an email.
3. **The webhook.** Developers → Webhooks → *Add endpoint*: `https://mahoraga.example.com/billing/webhook`,
   sending `checkout.session.completed`, `customer.subscription.created`, `.updated`, `.deleted`, `.paused`,
   `.resumed`, `invoice.paid` and `invoice.payment_failed`. Its signing secret (`whsec_…`) is
   `STRIPE_WEBHOOK_SECRET`. Stripe shows each delivery and the answer: 400 is a wrong secret; 503 a moment
   Stripe could not be read back, and it sends it again.
4. **The portal**, where people pay what is owed, change their card or cancel: Settings → Billing → Customer
   portal → *Activate*, with payment methods and invoice history on, cancelling **at the end of the billing
   period**, and switching plans **between the membership's and Starter's prices only** (off, if there is no
   Starter plan, or in an account that sells other things): it is how somebody moves between Starter and
   Member. The upgrade page's *Switch to Member* and *Switch to Starter* open Stripe's confirm screen for it, and
   *Cancel membership* (there and in Settings) the one for cancelling; with switching off Stripe refuses the
   first two, and the API's log says "the subscription update feature in the portal configuration is
   disabled". Its redirect link the site's own address. The site opens
   this portal for each person already signed in to it (Settings → *Manage membership*, and *Pay now*); the
   login link Stripe shows on that page opens the same portal for somebody arriving from Stripe's emails,
   after a code by email, and the site does not need it.
5. **A payment that fails** (Settings → Billing → Subscriptions and emails → Manage failed payments): the
   account is on the free plan the moment one fails and a member again once it is paid, through the portal's
   *Update payment method*, which pays what is owed with the new card. The sandbox retries 9 times over two weeks and then
   **cancels** the subscription, after which the person starts again from the site's form, without a
   trial. Set the live account the same. Turn on Stripe's emails for receipts, failed payments and the
   **reminder before a trial ends**: Mastercard's rules ask for the terms by email on any free trial and a
   reminder on one longer than seven days; for a trial of seven days or less Stripe sends it as it starts.
6. **The currency.** Stripe's Adaptive Pricing shows each person their own currency: from Hungary the form
   says HUF 2,266 with a switch to GBP. Settings → Payments → *Adaptive Pricing* turns that off if everybody
   should pay £4.99.
7. **Cloudflare** must let Stripe through: if Bot Fight Mode or a WAF rule is on, add a rule that skips them
   for the path `/billing/webhook`.
8. Put the **four** values in `certificates/server.env` (the secret key, the publishable key, the price and
   the webhook secret: nothing else of Stripe's), and run `deploy/deploy.sh` with no names: the membership is
   in `libs`, which every service reads (the alerts and the harvest ask it too). **Every account that
   exists then is given free access, once** (`python -m libs.db`, the deploy's schema step); everybody who
   signs up afterwards picks the free plan or Member on the page after the email link, Member starting the
   trial in Stripe's checkout there.
   Then sign up as a member with a real card of your own and cancel in the portal the same day: nothing is
   charged until the trial ends.

**Changing a price.** A new price is for people who join after it. Everybody already paying stays at the
price they joined at, for as long as that subscription runs: the pricing cards say "Price locked for life", and
the Terms promise it (8.4). Stripe never edits a price, so this is how a price changes:

1. Product catalog → **the plan's own product** ("Mahoraga - Tier 1" or "Mahoraga - Starter") → *Add another
   price*: recurring, monthly, the new amount. Stripe refuses to *edit* a price somebody pays, but a second
   price beside it on the same product is always allowed. Not a new product: the site tells Starter from Member
   by the product, so a Starter subscriber whose price is on another product is read as a Member and given CVs
   and letters, and the API's log says "neither plan's".
2. Settings → Billing → Customer portal → switching plans: on that product, put the new price in place of the
   old one (Stripe lists one monthly price per product there). Until then *Switch to Member* and *Switch to
   Starter* are refused.
3. In `certificates/server.env`, the new `price_…` in `STRIPE_PRICE_ID` or `STRIPE_STARTER_PRICE_ID`, then
   `deploy/deploy.sh api`. The landing page, the sign-up and every new payment form use it from then on.
4. On the old price, *Archive*: nobody new can join at it, and every subscription on it keeps being billed at it.
5. If RoleLogic's Discord roles are set by price rather than by product, add the new price there too.

What the old price does not survive: a switch of plan (the switch is to the other plan's price now, and
switching back is at today's price too), and a subscription that ends, cancelled or cancelled by Stripe after
failed payments (Terms 8.4: a new one is at the price of the day). Free access keeps it: it pauses billing and
leaves the subscription as it is. People already paying are never moved to a new price: both plans are sold
as locked, and the 30 days' notice of Terms 8.5 is only for a plan that isn't.

**Once, after deploying the commit that keeps each account's own price** (2026-12-17): run the re-read below.
Every account then holds the price it pays (`subscription_price`), which Settings and Admin's "a month" read;
until it is read, Admin says "Not read from Stripe yet". Any "neither plan's" line it logs names a subscription on
a price from an older product, read as Member.

**Moving from test keys to live ones on the server**, if you ever tested there: run, once, after the deploy
with the live keys, `deploy/compose.sh run --rm --no-deps --entrypoint python api -m services.api.billing_routes`.
It reads every account from Stripe again. Live Stripe has no test customer, so an account that "paid" in
test mode is on the free plan, and becomes a member through the real payment form, with its free trial.

**On your laptop**, `certificates/stripe.env` holds the sandbox's values (`scripts/dev.sh` reads it). Stripe
cannot reach `localhost`, so the site reads Stripe when you come back from its form or portal, which is
enough to try it. For webhooks too, run the Stripe CLI, `stripe listen --forward-to
localhost:8000/billing/webhook`, whose `whsec_…` is already in that file. With `STRIPE_TEST_SECRET_KEY` and
`STRIPE_PRICE_ID` set, `pytest tests/test_billing_stripe.py` re-checks the membership against the sandbox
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
