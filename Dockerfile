# Rollcast as a container: the web API by default, or any other rollcast command.
FROM ghcr.io/astral-sh/uv:0.11-python3.13-trixie-slim AS build
WORKDIR /build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src src
RUN uv sync --locked --no-default-groups --no-editable

FROM python:3.13-slim-trixie
COPY --from=build /build/.venv /build/.venv
ENV PATH=/build/.venv/bin:$PATH PYTHONUNBUFFERED=1
RUN useradd --uid 10001 rollcast
USER 10001
WORKDIR /data
EXPOSE 8765
HEALTHCHECK --start-period=10s CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8765/health')"]
ENTRYPOINT ["rollcast"]
CMD ["serve", "--host", "0.0.0.0"]
