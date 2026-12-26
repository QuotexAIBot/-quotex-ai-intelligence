# Deployment (all accounts in your name)
Never paste keys into chat, code or GitHub. Enter them only in each host's environment settings.

## 1. GitHub
Create a **private** repository, then from the project folder:

    git init && git add . && git commit -m "Initial release"
    git branch -M main && git remote add origin https://github.com/YOU/REPO.git && git push -u origin main

Check the Actions tab: the CI run is the first real test of FastAPI, npm install and type checking. Fix failures before deploying.

## 2. Supabase (database and login)
1. Create a project. SQL Editor: paste and run `database/schema.sql`.
2. Authentication settings: **turn public sign-ups off**.
3. Authentication > Users: add your user with a strong password.
4. SQL Editor: `update public.profiles set role='admin' where email='you@example.com';`
5. Note the Project URL, anon key and service_role key (the last is secret, backend only).

## Backend on Railway (alternative to Render)
Railway builds the root `Dockerfile` (leave Root Directory empty) and serves the frontend and API together. Leave the Build and Start Commands empty so the Dockerfile's `CMD` is used; a custom start command runs without a shell, so `$PORT` would not expand. Set the healthcheck path to `/api/health` and set SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_SERVICE_ROLE_KEY and APP_SECRET. Run `database/schema.sql` (step 2) first: the health check reads settings from Supabase.

## 3. Backend on Render
New > Blueprint > your repository (`render.yaml`). Enter SUPABASE_URL, SUPABASE_ANON_KEY, SUPABASE_SERVICE_ROLE_KEY. Check `https://<name>.onrender.com/api/health` shows `"auth": "supabase"`.
Keep APP_SECRET unchanged afterwards, or saved models must be retrained. For automatic predictions, set `QAI_SCHEDULER_ENABLED=1` and `QAI_SCHEDULER_INTERVAL=5` in Render's environment. Keep one backend instance to avoid duplicate feed polling. For an authorised HTTPS feed, set `LIVE_FEED_URL` and `LIVE_FEED_TOKEN`; never use Quotex passwords, cookies, or private endpoints.
Any Docker host also works with the included Dockerfile (it serves frontend and API together).

## 4. Frontend on Netlify
Import the repository (`netlify.toml` is detected). Set `API_URL=https://<name>.onrender.com`, deploy. Then set ALLOWED_ORIGINS on Render to your Netlify address (no trailing slash) and redeploy.

## Domain and SSL
Netlify: Domain management > add domain, then create the DNS records it shows. HTTPS certificates are issued automatically by Netlify and Render.

## Admin login
Open the site and sign in with the Supabase user you promoted. Reset passwords in Supabase.

## Free-tier limits (check current terms)
- Render free services sleep when idle (slow first request), have little memory/CPU (train on a few thousand candles; large training may fail) and lose local disk (models are stored in the database).
- Supabase free projects pause after inactivity, have a small storage quota and limited backups.
- Rate limiting is in memory, per single instance.

## Backup
Admin > Database > Export for a JSON copy (predictions included for reference; restore covers assets, settings, candles only). For a full backup use `pg_dump` with the Supabase connection string, kept somewhere private.
