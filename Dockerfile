# Build tippecanoe (makes the PMTiles file)
FROM debian:bookworm-slim AS tippecanoe
RUN apt-get update && apt-get install -y build-essential git libsqlite3-dev zlib1g-dev
RUN git clone --depth 1 --branch 2.79.0 https://github.com/felt/tippecanoe /tippecanoe \
    && make -C /tippecanoe -j \
    && make -C /tippecanoe install

FROM ghcr.io/astral-sh/uv:python3.10-bookworm-slim
COPY --from=tippecanoe /usr/local/bin/tippecanoe /usr/local/bin/tippecanoe

WORKDIR /code
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
ENV PATH="/code/.venv/bin:$PATH" PYTHONUNBUFFERED=1

# Install DuckDB extensions now so runs don't download them
RUN python -c "import duckdb; duckdb.sql('INSTALL spatial; INSTALL httpfs')"

COPY dep_buildings dep_buildings
