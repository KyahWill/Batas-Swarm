# syntax=docker/dockerfile:1
# Orchestrator runtime image. Deployed as the single SAE container in prod
# (doc 08); also used as the `orchestrator` service in the dev compose stack.
FROM python:3.11-slim

COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /uvx /bin/

# Venv lives outside /app so a bind-mounted source tree (compose hot-reload)
# never shadows the installed dependencies. Use the image's interpreter, not
# a uv-managed download.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

# Corporate TLS interception (e.g. Zscaler): the build fetches from PyPI, so
# an intercepting proxy's root CA must be trusted inside the build. Drop the
# CA as a PEM *.crt into certs/ (gitignored; ships empty otherwise):
#   security find-certificate -a -c Zscaler -p \
#     /Library/Keychains/System.keychain > certs/zscaler.crt
COPY certs/ /usr/local/share/ca-certificates/local/
RUN update-ca-certificates
ENV SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt

# Dependency layer: invalidated only when the lockfile changes.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

COPY . .

RUN useradd --no-create-home --shell /usr/sbin/nologin app
USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"

CMD ["fastapi", "run", "main.py", "--host", "0.0.0.0", "--port", "8000"]
