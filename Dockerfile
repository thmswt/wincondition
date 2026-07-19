# Backend image for hosted deployment (docs/history/remote_client_architecture.md
# §5). Build context MUST be the repo root, not backend/ — backend/app/config.py
# inserts the repo root onto sys.path so `backend/app` can `import analyzer` and
# read `reference/*.json`, and that layout has to exist inside the image too.
#
#   docker build -f Dockerfile -t wincondition-backend .

FROM python:3.14-slim AS deps
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

FROM deps AS final
WORKDIR /app

# Only what backend/app actually imports or reads at runtime — never the
# frontend/client trees, the addon, or dev-only tooling.
COPY analyzer/ analyzer/
COPY reference/ reference/
COPY backend/ backend/
COPY analyze.py analyze.py
# db/migrate.py + db/migrations/*.sql — so `docker compose exec backend
# python db/migrate.py` works against the live DB without a separate host
# Python/psycopg install. db/init/*.sql is Postgres-container-only (mounted
# straight into the db service in docker-compose.yml) and isn't needed here,
# but copying the whole tree is simpler than picking files apart and the
# generator scripts add negligible image size.
COPY db/ db/

RUN useradd --create-home --uid 10001 wincondition \
    && mkdir -p /app/out /app/backend/uploads \
    && chown -R wincondition:wincondition /app
USER wincondition

EXPOSE 8000
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000"]
