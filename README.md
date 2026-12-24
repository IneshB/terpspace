# TerpSpace

TerpSpace helps University of Maryland, College Park students find classrooms that are
scheduled to be free, now or at a future time, using published class schedules.

It is an independent student project. It is not affiliated with or endorsed by the
University of Maryland. "Scheduled free" means no class is listed; it does not mean a room
is empty, unlocked or open to you.

**Status:** early development, targeting Spring 2027.

## Layout

- `frontend/`: Next.js app
- `backend/`: FastAPI service, schedule ingestion and the availability engine
- `docs/`: data source notes and deployment guide
- `scripts/`: repository helpers

## Run locally

```bash
docker compose up -d db
cd backend && uv sync && uv run uvicorn app.main:app --reload   # http://localhost:8000/docs
cd frontend && npm ci && npm run dev                            # http://localhost:3000
```

## License

MIT
