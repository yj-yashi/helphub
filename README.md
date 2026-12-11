# HelpHub

A real-time donation and aid platform. NGOs post needs (food, medical, shelter…) with a map pin and a unit goal; donors see the nearest needs first, pledge units, and message the NGO. Every page updates live when anyone posts, pledges or messages.

**Live:** https://helphub-encj.onrender.com · Free tier: the first load after idle takes ~30 s to wake.

## Features
- Two roles (NGO / donor) with scrypt-hashed passwords and bearer tokens; role rules enforced server-side
- Interactive Leaflet map, category filter, and "nearest to me" ordering by haversine distance
- Pledges are atomic (`BEGIN IMMEDIATE`): concurrent donors can never pledge past the goal (tested with 25 simultaneous donors)
- Live updates over Server-Sent Events, no polling
- Per-need message thread between donors and the owning NGO
- Per-IP rate limit on sign-up/login; all user text is HTML-escaped in the UI

## Run
```
pip install -r requirements-dev.txt
uvicorn app.main:app --reload     # http://localhost:8000
pytest -q
```

## Stack
FastAPI, SQLite (WAL), vanilla JS, Leaflet (vendored), Docker, Render, GitHub Actions.

## Limits
SQLite on Render's free tier lives on ephemeral disk, so data resets on redeploy. Fine for a demo, not for real donations: **no payments, no moderation, no email verification.**

## Demo data
An empty database is seeded on startup with 9 clearly labelled `[Demo]` needs from fictional NGOs (real city coordinates, fictional organisations and quantities). Demo accounts use a reserved `.invalid` email domain and are excluded from the header statistics. Disable with `HELPHUB_SEED=0`.
