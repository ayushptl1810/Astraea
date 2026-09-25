# FastAPI backend

Install the API dependencies into the project environment:

```bash
venv/bin/pip install -r api/requirements.txt
```

Run locally:

```bash
venv/bin/uvicorn main:app --reload
```

The API stores incidents below `INCIDENT_STORAGE_ROOT` when set, otherwise
`data/incidents/`. Clients upload artifacts; they never submit server-side
filesystem paths.

Primary endpoints:

- `POST /api/v1/incidents` — upload `stage1_geojson` or `sar_geotiff`, plus optional `ais_csv`.
- `POST /api/v1/incidents/{incident_id}/run` — queue Stage 1–3, tracking, and evidence generation.
- `GET /api/v1/incidents/{incident_id}` — inspect job and stage status.
- `GET /api/v1/incidents/{incident_id}/attribution` — Stage 2 result.
- `GET /api/v1/incidents/{incident_id}/forecast` — Stage 3 result.
- `GET /api/v1/incidents/{incident_id}/evidence` — USP evidence JSON.
- `GET /api/v1/incidents/{incident_id}/evidence/markdown` — USP evidence Markdown.
- `GET /api/v1/incidents/{incident_id}/tracking` — repeat-offender summary or `?mmsi=...` history.
- `POST /api/v1/response/tactics` — response tactic recommendations.
- `POST /api/v1/incidents/{incident_id}/response/priority` — MPA priority overlay; requires `WDPA_TOKEN` on a cache miss.
- `GET /api/v1/response/icg-regions` — official coordinating-authority regions.

Set `API_KEY` before exposing the service outside localhost. Protected routes
then require `X-API-Key`; health and OpenAPI documentation remain public.
