FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ENVIRONMENT=production
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY backend/app/ ./backend/app/
COPY backend/migrations/001_initial_schema.sql backend/migrations/002_google_oauth.sql backend/migrations/003_shortlist.sql ./backend/migrations/
COPY backend/data/india_search.db backend/data/telangana_districts.geojson backend/data/telangana_places.db backend/data/telangana_water_resources.json backend/data/telangana_water_resources_2024.json ./backend/data/
COPY scripts/start_release.py scripts/check_release_assets.py ./scripts/
RUN useradd --system --create-home locallens && install -d -o locallens -m 0700 /app/backend/data/reports
USER locallens
RUN python -m scripts.check_release_assets
HEALTHCHECK --interval=30s --timeout=12s --start-period=30s --retries=3 CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.getenv('PORT', '8000') + '/health', timeout=11).close()"
CMD ["python", "-m", "scripts.start_release"]
