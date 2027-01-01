# Tippet

**What you read. What you write.**

Tippet is a Django site for publishing essays, keeping attributed highlights and sharing a personal list of five favourite articles. The Tippet Five is an independent editorial section whose contributors do not need accounts.

## Run locally

Use Python 3.12 and PostgreSQL. Create a database named `tippet` on your local PostgreSQL instance. The database role in `DATABASE_URL` needs permission to create a database when running the Django test runner.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
createdb tippet
python manage.py migrate
python manage.py runserver
```

Open [Tippet locally](http://127.0.0.1:8000/). Update `DATABASE_URL` if PostgreSQL uses a different host, port or role. If the database already exists, skip `createdb`.

```sh
python manage.py seed_dev
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

The development seed creates ten essays, fifteen highlights and five favourites at `/tom/`, plus three clearly fictional editorial editions at `/five/`. Run it on a development database. It refuses to run with `DEBUG=false`, and the deployment configuration never calls it. The sample account has an unusable password by default. Set `TIPPET_SEED_PASSWORD` before seeding if you need to sign in as that account. The homepage opens on Highlights and features the first active superuser with a public profile. Until one is available, it shows the built-in example, which works independently of the seed command. Skip seeding if you want to register `tom` on that database.

## Create your account

With registration closed, run `python manage.py createsuperuser`. Enter your email, the username you want in your permanent URL, and your display name. This gives you both a Tippet account and access to Django admin. Sign in with your email at `/account/login/`. For additional invited accounts, add users in Django admin.

Once signed in, use **Settings** to add your bio and links, make your profile public, verify your email, change your password, download your data or delete the account. Public signup creates a permanent page address from the display name. New accounts start with private profiles. Public registration is controlled by `REGISTRATION_OPEN`. In development, verification and password reset links appear in the application terminal.

Use **Visitor preview** to see the published entries on your profile while it is private. The essay and highlight editors also provide individual previews. **Save privately** is the default highlight action, and Ctrl or ⌘ + Enter invokes it. Add Shift to publish. **My Five** supports saving a partial draft and reordering selections using the move buttons.

## Manage The Tippet Five

At `/admin/`, create an **Editorial contributor**, then create an **Editorial edition** for that contributor. Enter a source URL, position, attribution and explanation for each selection. You can save a draft, then open **Preview edition** from the edit screen. When five selections are ready, record editorial approval and set the status to **Published**. Leave the publication date blank to publish immediately, or supply a date to schedule visibility. Positions can be swapped together in one save.

Contributor slugs are chosen at creation and remain fixed. Internal contact email stays in admin. The MVP supports one edition per contributor.

## Reader

Open **Reader** from the workspace and paste a public article link. Select text in the article and press Enter or choose **Highlight selection**. Click a highlight to add a note. Use **Saved articles** to reopen a page without fetching it again.

Reader saves the text snapshots, highlights and notes in IndexedDB in your current browser profile. The server fetches and extracts article text on demand. Clearing Tippet’s site data removes the local copies. Pages that require JavaScript, a publisher login or a particular browser session may need the original site.

## Podcasts

Superusers can open **Podcasts** in the workspace, search the Apple Podcasts catalogue for a show, and choose an episode from the publisher’s public RSS feed. You can filter the show’s episodes by title. Play or seek to the point you want to capture, then select **Save last minute**. Early in an episode, Tippet saves from the beginning up to the playhead. Each transcript becomes a private highlight with the episode title and time range. You can also open a downloaded episode.

If the feed links a timed VTT or SRT transcript, Tippet uses the captions for that minute when available. Otherwise, the browser transcribes the clip locally using [Whisper Tiny](https://huggingface.co/Xenova/whisper-tiny). The first transcription downloads the model and runtime. Tippet can relay episode audio when the publisher blocks direct browser reads. Audio downloads for transcription are limited to 200 MB, and local transcription is set to English for episodes up to three hours.

## Install the bookmarklet

Sign in, open **Highlights**, and choose **Install the bookmarklet**. Drag **Save to Tippet** onto the browser bookmarks bar. Click it once on an article page to pin a **Tippet** button in the corner, select a passage, then press the button. Tippet opens the capture form in a new tab and pre-fills the passage, page title and URL. If you already have a selection when you click the bookmark, Tippet opens immediately and leaves the page button for later saves. Type a note if you like, then press Enter to save privately. Use Shift+Enter for a new line in your note. Open **Source details** to correct the attribution. Browsers do not allow a global keyboard shortcut without an extension; on macOS, Control+F2 (or Fn+Control+F2) can reach Chrome’s menu bar to run the bookmark from the keyboard.

The selected passage travels in the URL fragment, which the capture page removes immediately. The browser holds it in temporary tab storage for up to fifteen minutes so it can survive sign-in. If a browser or page blocks the bookmarklet, paste the selected text and URL into **New highlight**.

## Environment

| Variable | Development | Railway |
| --- | --- | --- |
| `DEBUG` | `true` | `false` |
| `SECRET_KEY` | Development value from `.env.example` | A strong, unique secret of at least 50 characters |
| `DATABASE_URL` | PostgreSQL connection string | Reference the PostgreSQL service's `DATABASE_URL` |
| `SITE_URL` | `http://127.0.0.1:8000` | `https://tippet.page` or your initial Railway domain |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1,[::1]` | Comma-separated domain names, without schemes (Railway’s public domain is added automatically when `RAILWAY_PUBLIC_DOMAIN` is set) |
| `CSRF_TRUSTED_ORIGINS` | Optional | Extra HTTPS origins, comma-separated; `SITE_URL`, `RAILWAY_PUBLIC_DOMAIN`, and `ALLOWED_HOSTS` are trusted automatically |
| `REGISTRATION_OPEN` | `false` by default | Set `true` to enable registration |
| `RESEND_API_KEY` | Console delivery | An API key for Resend HTTPS delivery |
| `EMAIL_HOST`, `EMAIL_PORT` | Console delivery | SMTP alternative, typically port 587 |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | Console delivery | SMTP credentials |
| `EMAIL_USE_TLS` | `false` by default | `true` by default |
| `DEFAULT_FROM_EMAIL` | Optional | An authorised sender address for your SMTP service |

## Deploy to Railway

1. Create a Railway service from this project and add PostgreSQL to the same Railway project.
2. Add the variables in the table to the web service. Select PostgreSQL’s `DATABASE_URL` as a reference variable. Configure Resend and a verified sender domain, or configure SMTP on Railway Pro or above.
3. Name the web service **Tippet**. Run `npm install` in the repo root, then use the included [.railway/railway.ts](.railway/railway.ts) for static collection, pre-deploy migrations, Gunicorn and health checks. Install [Railway CLI](https://docs.railway.com/develop/cli) **5.63+** (`brew upgrade railway` or the install script), link the project (`railway login`, `railway link`), review `railway config plan`, and apply to the intended environment. You can also enter these same commands in the Railway service settings:

   | Setting | Value |
   | --- | --- |
   | Build command | `python manage.py collectstatic --noinput` |
   | Pre-deploy command | `python manage.py migrate --noinput` |
   | Start command | `gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --threads 4` |
   | HTTP health check path | `/health/` |

   Add a Railway or custom domain and set both `SITE_URL` and `ALLOWED_HOSTS` accordingly.
4. Use a Railway SSH session to run `python manage.py createsuperuser`. Sign in and check that verification and reset emails are delivered before opening registration.
5. Configure database backups before relying on the service for your only copy of your writing.

[Railway’s Django deployment guide](https://railway.com/guides/django) · [Railway infrastructure as code](https://docs.railway.com/infrastructure-as-code) · [Railway email guidance](https://docs.railway.com/networking/outbound-networking#email-delivery)

## Implementation boundaries

Metadata retrieval reads a bounded HTML response directly from an IP resolved and checked for each request and redirect. Pages that require JavaScript, authentication, unsupported ports or special HTTP headers may need manual attribution. Shared source records are keyed by conservative URL normalisation. User-entered attribution stays on each entry.

Once an entry has been made public, changing it to private removes it from subsequent Tippet responses and discovery endpoints. External feed readers and search engines can retain copies they have already fetched. Profile feeds are available at `/<username>/rss/`. The sitemap index is at `/sitemap.xml`.

Inter is self-hosted under the [SIL Open Font License](static/fonts/Inter-OFL.txt).
