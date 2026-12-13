# Deploying on one EC2 server

Four containers: `web` (Caddy + React build), `backend` (Django), `email` (FastAPI), `db` (PostgreSQL).
Only `web` is reachable from the internet.

## 1. Create the server
- Ubuntu LTS, `t3.medium` (4 GB RAM), 30 GB disk.
- Security group: port 22 from your IP only; ports 80 and 443 from anywhere.
- Attach an Elastic IP so the address survives restarts.
- Optional but recommended: point a domain's A record at that IP.

## 2. Install Docker
    curl -fsSL https://get.docker.com | sudo sh
    sudo usermod -aG docker $USER   # then log out and back in

## 3. Get the code and configure it
    git clone <your-repo-url> salesauto && cd salesauto
    cp .env_example .env
    nano .env

Fill in at least:
- `DJANGO_SECRET_KEY`: generate with `openssl rand -base64 48`
- `POSTGRES_PASSWORD`: a long random value
- `DJANGO_ALLOWED_HOSTS`: your domain or IP
- the API keys and SMTP settings

With a domain, also set `SITE_ADDRESS=app.example.com` and
`CSRF_TRUSTED_ORIGINS=https://app.example.com`. HTTPS is then automatic.
Without a domain the site runs on plain HTTP, so passwords travel unencrypted: use it only to test.

## 4. Start
    docker compose up -d --build
    docker compose exec backend python sales/manage.py createsuperuser

Open your domain or IP and log in.

## Everyday commands
    docker compose ps
    docker compose logs -f backend
    git pull && docker compose up -d --build     # deploy an update

## Back up the database
    docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > backup-$(date +%F).sql

Copy backups off the server (for example to S3). `docker compose down -v` deletes the database.

## Before sending real email
Every message goes to `EMAIL_TEST_RECIPIENT` while `EMAIL_TEST_MODE=true` (the default).
Set `EMAIL_TEST_MODE=false` in `.env` only when you are ready to email real contacts, then run
`docker compose up -d` to apply it.

## Limits of this setup
The pipeline runs inside the backend process, so keep a single server and a single gunicorn worker.
A restart or deploy stops any pipeline run in progress.
