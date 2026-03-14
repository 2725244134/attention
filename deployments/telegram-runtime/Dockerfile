FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1
ENV UV_COMPILE_BYTECODE=1

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY . /app

RUN uv sync --frozen --no-dev

COPY deployments/telegram-runtime/entrypoint.sh /entrypoint.sh
COPY deployments/telegram-runtime/workspace /workspace

RUN chmod +x /entrypoint.sh /workspace/startup.sh

ENV PATH="/app/.venv/bin:${PATH}"

WORKDIR /workspace

ENTRYPOINT ["/entrypoint.sh"]
