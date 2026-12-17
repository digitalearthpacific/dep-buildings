# Build tippecanoe (makes the PMTiles file)
FROM debian:bookworm-slim AS tippecanoe
RUN apt-get update && apt-get install -y build-essential git libsqlite3-dev zlib1g-dev
RUN git clone --depth 1 --branch 2.79.0 https://github.com/felt/tippecanoe /tippecanoe \
    && make -C /tippecanoe -j \
    && make -C /tippecanoe install

FROM ghcr.io/astral-sh/uv:python3.10-bookworm-slim AS app
COPY --from=tippecanoe /usr/local/bin/tippecanoe /usr/local/bin/tippecanoe

WORKDIR /code
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
ENV PATH="/code/.venv/bin:$PATH" PYTHONUNBUFFERED=1

# Install DuckDB extensions now so runs don't download them
RUN python -c "import duckdb; duckdb.sql('INSTALL spatial; INSTALL httpfs')"

COPY dep_buildings dep_buildings

# Test image: adds pytest and the tests. CI runs it before pushing the image.
FROM app AS test
RUN uv sync --frozen --no-install-project
COPY tests tests
CMD ["pytest"]

# The image Argo runs. It is the last stage, so a plain `docker build` makes it.
FROM app
