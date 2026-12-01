# Deploying to AWS Lightsail

A complete, follow-along guide to putting the tracker online on a fresh AWS
Lightsail server. Budget ~20 minutes. Total cost: **$5/month** for the server
(plus ~$12/year if you buy a domain for HTTPS, which you should).

The app is built so the server needs no Node and no Postgres — it runs on
Python + SQLite, and `deploy/setup.sh` installs everything in one command.

---

## What you'll end up with

- A $5/mo Ubuntu server running the app behind nginx.
- A fixed IP address that never changes.
- A single login (username + password you choose) protecting every page.
- Automated daily database backups on the box, plus whole-server snapshots.
- (Recommended) A domain name with free HTTPS, so logins and customer data
  are encrypted in transit.

---

## Step 1 — Create the Lightsail instance

1. Go to <https://lightsail.aws.amazon.com/> and sign in (create a free AWS
   account if you don't have one).
2. Click **Create instance**.
3. **Instance location**: leave the default region, or pick the one closest to
   Massachusetts (e.g. `us-east-1, Virginia`).
4. **Platform**: **Linux/Unix**.
5. **Blueprint**: choose **OS Only → Ubuntu 22.04 LTS** (not an app blueprint).
6. **Instance plan**: the **$5/month** plan (1 GB RAM, 2 vCPU, 40 GB SSD) is
   plenty. The cheapest ($3.50) also works; $5 gives more headroom.
7. Name it something like `concrete-tracker`.
8. Click **Create instance**. Give it a minute to boot (state → *Running*).

---

## Step 2 — Give it a permanent IP (static IP)

By default the public IP changes every reboot. Pin it:

1. In Lightsail, open your instance → **Networking** tab.
2. Under **Public IP**, click **Attach static IP** (or **Create static IP**).
3. Name it (e.g. `concrete-tracker-ip`) and attach it to the instance.

Write down this IP — you'll use it to connect and (later) point a domain at it.
A static IP attached to a running instance is **free**.

---

## Step 3 — Open the firewall

Still on the **Networking** tab, under **IPv4 Firewall**, make sure these rules
exist (add any that are missing):

| Application | Protocol | Port |
|-------------|----------|------|
| SSH         | TCP      | 22   |
| HTTP        | TCP      | 80   |
| HTTPS       | TCP      | 443  |

SSH (22) is there by default. **Add HTTP (80) and HTTPS (443).**

---

## Step 4 — Connect to the server

Easiest: click the **orange terminal / "Connect using SSH"** button on the
instance page — it opens a browser terminal, already logged in as user
`ubuntu`. (You can also use your own SSH client with the key you download from
Lightsail → Account → SSH keys, but the browser button needs nothing.)

Everything below is typed into that terminal.

---

## Step 5 — Get the code onto the server

```bash
git clone https://github.com/DMota18/concrete-job-tracker-demo.git
```

If you keep your own copy of the code in a **private** repo instead, a plain
clone will ask for a password. Give the server a read-only **deploy key**:
run `ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519 -N ""` on the server, add the
contents of `~/.ssh/id_ed25519.pub` under your repo's **Settings → Deploy keys**
(leave write access off), then clone with the `git@github.com:…` SSH URL.

---

## Step 6 — Run the one-command setup

```bash
cd concrete-job-tracker-demo
sudo bash deploy/setup.sh
```

It will:

- install Python and nginx,
- create the virtual environment and install dependencies,
- **ask you to choose the app's login username and password** — pick a strong
  password; this is what protects all your customer data,
- generate all the server secrets automatically,
- install and start the app as a service (auto-restarts on crash/reboot),
- install the **daily backup timer**,
- configure nginx to serve it on port 80.

When it finishes it prints the URL. Open **`http://YOUR-STATIC-IP/`** in a
browser and log in with the username/password you just set. You're live.

> Want to show it off with fake data first? Run
> `sudo bash deploy/setup.sh --demo` instead — it seeds realistic Massachusetts
> demo jobs. Don't use `--demo` on the instance that will hold real records.

---

## Step 7 — Turn on HTTPS (do this before real customer data)

Right now the site is `http://` — logins and data travel **unencrypted**. To
fix that you need a domain name pointed at your server, then a free certificate.

1. **Buy a domain** (~$12/yr) from any registrar (Namecheap, Google Domains,
   Cloudflare, etc.). Something like `nestampedconcrete.com`.
2. **Point it at your server**: in the registrar's DNS settings, create an
   **A record** for `@` (and one for `www`) whose value is your Lightsail
   **static IP**. DNS can take a few minutes to a few hours to propagate.
3. Once `http://your-domain.com/` loads the app, get the certificate — the
   setup script printed these two commands, run them on the server:
   ```bash
   sudo apt install -y certbot python3-certbot-nginx
   sudo certbot --nginx -d your-domain.com -d www.your-domain.com
   ```
   Answer its prompts (enter an email, agree to terms, choose **redirect** so
   `http` auto-upgrades to `https`). Certbot edits nginx and reloads it.

Now `https://your-domain.com/` is encrypted, and it auto-renews the cert.

---

## Step 8 — Turn on whole-server snapshots (disaster recovery)

The app already keeps daily database backups **on the box** (in
`~/concrete-job-tracker-demo/backups/`). That protects you from a bad delete. To also
survive the whole instance dying:

1. Lightsail → your instance → **Snapshots** tab.
2. Enable **Automatic snapshots** and pick a daily time (e.g. 3 AM).

Snapshots cost ~$0.05/GB/month. You can restore a whole new instance from one
in a couple of clicks.

---

## Updating the app later

For a normal code update, you only need to pull and restart — **do not re-run
`setup.sh`** for routine updates:

```bash
cd ~/concrete-job-tracker-demo
git pull
sudo systemctl restart concrete-tracker
```

Only re-run `sudo bash deploy/setup.sh` when dependencies changed
(`requirements.txt`) or you're setting up a new server. It's idempotent and
keeps your `.env`, databases, and (now) your nginx/HTTPS config untouched.

> Historical note: an earlier `setup.sh` rewrote the nginx site file on every
> run, which tore down the HTTPS block certbot had added. That's fixed — it now
> leaves an existing nginx config in place — but the habit of "just `git pull` +
> restart" for code changes is still the right one. If HTTPS ever does go
> missing after a change, reinstate it with:
> `sudo certbot --nginx -d your-domain.com` (choose *reinstall*).

---

---

## Demo instance (fictional data, same server)

For interviews and walkthroughs, a second copy of the tracker can run beside
the real one on the same server, at its own address with its own login:

```bash
cd ~/concrete-job-tracker-demo
git pull
sudo bash deploy/demo-setup.sh demo.your-domain.com
```

It lives in `~/nesc-demo` with its own data files, login, service
(`concrete-demo`) and nginx site, shows a "DEMO — fictional data" banner, and
is seeded with invented customers by `seed_demo.py`. The script refuses to seed
anything outside the demo folder, so the real tracker's data is never touched.
Then add a GoDaddy A record for `demo` pointing at the server's static IP and
run `sudo certbot --nginx -d demo.your-domain.com` (sign-in needs HTTPS).

- Reset the demo data: `sudo bash deploy/demo-setup.sh demo.your-domain.com --reset`
- Update the demo's code: run the same setup command again (it pulls first)
- Remove it: `sudo systemctl disable --now concrete-demo`, delete
  `/etc/nginx/sites-enabled/concrete-demo`, reload nginx

## Handy commands

```bash
# Is the app running?
systemctl status concrete-tracker

# Watch the live logs (Ctrl-C to stop)
journalctl -u concrete-tracker -f

# Force a database backup right now
sudo -u ubuntu ~/concrete-job-tracker-demo/.venv/bin/python -m backup

# List the backups on the box
ls -lh ~/concrete-job-tracker-demo/backups/

# Restart after a config change
sudo systemctl restart concrete-tracker
```

### Restoring from a backup

Snapshots are timestamped copies. To roll back the leads database:

```bash
cd ~/concrete-job-tracker-demo
sudo systemctl stop concrete-tracker
cp backups/data-YYYYMMDD-HHMMSS.db data.db      # pick the snapshot you want
sudo systemctl start concrete-tracker
```

---

## Troubleshooting

- **Browser shows nothing / connection refused** → check the firewall has
  HTTP (80) open (Step 3), and `systemctl status concrete-tracker` shows
  *active*.
- **`git clone` asks for a username/password** → you're cloning a private
  copy of the repo. Follow the deploy-key note in Step 5: confirm the public
  key is listed under that repo's Deploy keys and that you cloned the
  `git@github.com:...` (SSH) URL, not the `https://` one.
- **502 Bad Gateway** → the app service isn't up; run
  `journalctl -u concrete-tracker -e` to see why (usually a bad value in
  `.env`).
- **certbot fails** → your domain's DNS A record isn't pointing at the static
  IP yet, or hasn't propagated. Confirm with `dig your-domain.com` (should show
  your IP), then re-run certbot.
- **`apt`/`setup.sh` hangs on "restarting services"** → Ubuntu's `needrestart`
  pops a full-screen prompt waiting for a keypress. Press Enter (Tab to `<Ok>`
  first if needed). To stop it recurring:
  `echo '$nrconf{restart} = "a";' | sudo tee /etc/needrestart/conf.d/99auto.conf`
- **Instance says "Running" but the site + SSH both time out** → the small
  instance ran out of memory and the OS hung. Stop then Start it from Lightsail
  (a plain reboot won't clear a hung OS). Prevent it with a swap file:
  ```bash
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && \
    sudo mkswap /swapfile && sudo swapon /swapfile && \
    echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
  ```
- **`dpkg was interrupted`** → an install was cut off (often by the hang above).
  Run `sudo dpkg --configure -a`, then retry the install.
- **Site can't be reached after a deploy** → if you re-ran `setup.sh` on an
  older checkout it may have removed the HTTPS block; reinstate it with
  `sudo certbot --nginx -d your-domain.com` and choose *reinstall*.
  For routine updates use `git pull` + `sudo systemctl restart concrete-tracker`
  instead (see **Updating the app later**).

---

## Cost summary

| Item | Cost |
|------|------|
| Lightsail instance ($5 plan) | $5.00 / month |
| Static IP (attached) | free |
| Automatic snapshots | ~$0.50–1.00 / month |
| Domain name (optional, for HTTPS) | ~$12 / year |
| HTTPS certificate (Let's Encrypt) | free |

**≈ $6/month, all in.**
