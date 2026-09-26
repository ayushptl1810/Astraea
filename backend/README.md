# Spill intelligence backend

```text
backend/
├── main.py                 # FastAPI entry point
├── config.py               # repository-rooted data locations
├── api/                    # HTTP routes, schemas, uploads, security
├── services/               # incident storage and pipeline orchestration
├── pipeline/               # domain modules
│   ├── attribution/
│   ├── evidence/
│   ├── forecast/
│   ├── response/
│   ├── spill_detection/
│   └── tracking/
├── scripts/                # repeatable exports and training utilities
├── tests/                  # backend test suite
├── data/                   # SAFE products, caches, cases, and artifacts
└── requirements.txt        # single backend environment
```

Run commands from the repository root so `backend` remains one importable
package and every data path resolves consistently.

Install the backend dependencies from the repository root:

```bash
venv/bin/pip install -r backend/requirements.txt
```

Run the API from the repository root:

```bash
venv/bin/uvicorn backend.main:app --reload
```

Or, from inside `backend/`:

```bash
uvicorn main:app --reload
```

The API stores incidents below `INCIDENT_STORAGE_ROOT` when set, otherwise
`backend/data/incidents/`. Clients upload artifacts; they never submit server-side
filesystem paths.

Primary endpoints:

- `POST /api/v1/incidents` — upload `stage1_geojson` or `sar_geotiff`, plus optional `ais_csv`.
- `GET /api/v1/demo-scenes` — backend-owned catalog for the retained Grande America and Ulysse replay scenes.
- `GET /api/v1/demo-scenes/{scene_id}/quicklook` — serve the selected scene's downloaded SAFE quick-look.
- `POST /api/v1/incidents/{incident_id}/run` — queue Stage 1–3, tracking, and evidence generation.
- `GET /api/v1/incidents/{incident_id}` — inspect job and stage status.
- `GET /api/v1/incidents/{incident_id}/attribution` — Stage 2 result.
- `GET /api/v1/incidents/{incident_id}/forecast` — Stage 3 result.
- `GET /api/v1/incidents/{incident_id}/evidence` — USP evidence JSON.
- `GET /api/v1/incidents/{incident_id}/evidence/markdown` — USP evidence Markdown.
- `GET /api/v1/incidents/{incident_id}/tracking` — repeat-offender summary or `?mmsi=...` history.
- `POST /api/v1/response/tactics` — response tactic recommendations.
- `POST /api/v1/incidents/{incident_id}/response/priority` — ecological/economic priority from OpenStreetMap protected areas, OBIS species (IUCN) and Global Fishing Watch effort (`GFW_TOKEN`); failed sources are listed in `gaps`. Also runs automatically as the `priority` pipeline stage (`priority.json`).
- `GET /api/v1/response/icg-regions` — official coordinating-authority regions.

Set `API_KEY` before exposing the service outside localhost. Protected routes
then require `X-API-Key`; health and OpenAPI documentation remain public.

The incident page requires this service. From the repository root, run:

```bash
uvicorn main:app --reload
```

The frontend defaults to `http://localhost:8000`; set
`NEXT_PUBLIC_BACKEND_URL` if the API is hosted elsewhere.
