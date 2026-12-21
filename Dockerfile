# One image per service, built from the workspace lock:
#   docker build --build-arg SERVICE=<svc> -t ... .
# Only the service and the kit are installed (non-editable); the image carries its own kit commit — a kit fix reaches
# a service with its next image.
#
# Process role is the first argument: `api` by default; `consumer | relay | worker | scheduler` are passed by docker
# compose as the container command. Migrations: `alembic -c /app/alembic.ini upgrade head` (one-shot compose service).

ARG PYTHON_IMAGE=python:3.14-slim

FROM ghcr.io/astral-sh/uv:0.10.8 AS uv

FROM ${PYTHON_IMAGE} AS build
ARG SERVICE
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
# Manifests first: the dependency layer is rebuilt only when the lock or a manifest changes.
COPY pyproject.toml uv.lock ./
COPY packages/kit/pyproject.toml packages/kit/
# One line per service: a service missing here installs without its dependencies.
COPY services/shop/pyproject.toml services/shop/
COPY services/paymock/pyproject.toml services/paymock/
RUN test -n "$SERVICE" || { echo "build with --build-arg SERVICE=<svc>"; exit 1; } \
 && uv sync --frozen --no-dev --package "$SERVICE" --no-install-workspace
COPY packages/kit/ packages/kit/
COPY services/${SERVICE}/ services/${SERVICE}/
RUN uv sync --frozen --no-dev --package "$SERVICE" --no-editable

FROM ${PYTHON_IMAGE}
ARG SERVICE
ENV SERVICE=${SERVICE} \
    PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
RUN useradd --system --uid 10001 --no-create-home app
COPY --from=build /opt/venv /opt/venv
COPY services/${SERVICE}/alembic.ini /app/alembic.ini
COPY services/${SERVICE}/migrations /app/migrations
WORKDIR /app
USER 10001
EXPOSE 8000
ENTRYPOINT ["sh", "-c", "exec python -m \"$SERVICE\" \"$@\"", "--"]
CMD ["api"]
