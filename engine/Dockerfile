ARG PYTHON_IMAGE=public.ecr.aws/docker/library/python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
FROM ${PYTHON_IMAGE} AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 UV_NO_PROGRESS=1 UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /build
RUN python -m pip install --no-cache-dir --upgrade pip==26.3
RUN pip install --no-cache-dir uv==0.13.4
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable --no-cache

FROM ${PYTHON_IMAGE} AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH=/opt/venv/bin:$PATH
ENV FORWARDED_ALLOW_IPS=127.0.0.1
RUN apt-get update && apt-get upgrade --yes --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
RUN python -m pip uninstall --yes pip
RUN groupadd --gid 10001 omnibook && useradd --uid 10001 --gid omnibook --no-create-home omnibook
COPY --from=build /opt/venv /opt/venv
COPY compose.yaml /opt/omnibook/quickstart/compose.yaml
COPY deploy /opt/omnibook/quickstart/deploy
COPY scripts/bootstrap_roles.sql /opt/omnibook/quickstart/scripts/bootstrap_roles.sql
RUN chmod -R a+rX /opt/omnibook/quickstart
USER 10001:10001
WORKDIR /app
EXPOSE 8000
CMD ["uvicorn", "omnibook.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-access-log", "--limit-concurrency", "64", "--timeout-keep-alive", "5", "--timeout-graceful-shutdown", "30"]
