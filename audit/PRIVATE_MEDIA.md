# Private media (CVs, claim documents, student evidence)

## What changed in the code

- New setting `PRIVATE_MEDIA_ROOT` (environment variable of the same name). Default: `backend/private_media`
  (`BASE_DIR / "private_media"`). It must be outside `MEDIA_ROOT` and outside any folder nginx serves.
- `DEFAULT_FILE_STORAGE` is now `apps.core.storage.PrivateRoutingStorage`. File names that start with one of these
  folders are written under `PRIVATE_MEDIA_ROOT`; everything else (avatars, logos, media library) is written under
  `MEDIA_ROOT` as before:
  - `cvs/` (career profile CV and user profile CV)
  - `application_cvs/` (CV snapshot on a job application)
  - `company_claim_documents/` (proof document for a company claim)
  - `student_evidence/` (reserved; no upload field exists yet)
- Reading looks in the private folder first and then in the old public path, so files uploaded before this change
  still open through the authorized endpoints (for example `GET /api/v1/employer/applications/<id>/cv/`).
- No model field changed and there is no migration. Database values stay as they are (`cvs/2026/12/x.pdf`).
- The `.gitignore` lists `backend/private_media/`.

## How nginx serves media today

`deploy/nginx.conf` (about line 132):

```
location /media/ {
    alias /var/www/usam/media/;
    expires 30d;
    add_header Cache-Control "public";
}
```

Everything under `/media/` is public, including old CVs and claim documents. `docker-compose.yml` mounts the volume
`media_files` at `/app/media` for the backend and the Celery worker. Nothing mounts a private folder yet.

## Lines the owner adds to nginx

Put these `location` blocks before the `/media/` block (nginx picks the longest matching prefix, so they win):

```
location ^~ /media/cvs/ { return 404; }
location ^~ /media/application_cvs/ { return 404; }
location ^~ /media/company_claim_documents/ { return 404; }
location ^~ /media/student_evidence/ { return 404; }
```

Then `nginx -t` and reload. This closes the old public copies even before they are moved. The private folder is never
under an nginx `alias` or `root`.

## Compose and environment (owner)

- Give the backend and the Celery worker a persistent volume for the private folder, for example
  `private_media_files:/app/private_media`, and keep `PRIVATE_MEDIA_ROOT` pointing at it (default
  `/app/private_media` when the code sits in `/app`). Without a volume, new CVs are lost when the container is
  replaced.
- Back this volume up with the database.

## Old files: the move needs the owner's approval and a backup

The code does not move anything. `python manage.py private_media_plan` is read-only: it counts, per type, the files
whose database name starts with a private folder and which still exist under `MEDIA_ROOT`, prints the planned
`source -> destination` pairs (`--limit` per type, default 20), and ends with `DRY RUN ONLY`. It has no apply option.

Before any move the owner approves it and a backup is taken of `MEDIA_ROOT` and of the database. The move is a copy to
`PRIVATE_MEDIA_ROOT` with the same relative path, a check that sizes match, and only then removal of the public copy.
Because reads fall back to the public path, the move can run while the site is live and in batches.

Until the files are moved, the four nginx `return 404` lines above are what keep the old copies private.
