# Один образ для трьох сервісів платформи; сервіс обирається командою запуску
FROM python:3.12-slim AS build
WORKDIR /build
COPY pyproject.toml .
COPY src ./src
RUN pip wheel --no-cache-dir --wheel-dir /wheels .

FROM python:3.12-slim
RUN useradd -r -u 10001 loghub && mkdir -p /var/lib/loghub && chown loghub /var/lib/loghub
COPY --from=build /wheels /wheels
RUN pip install --no-cache-dir /wheels/*.whl && rm -rf /wheels
USER loghub
ENV PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["uvicorn", "--factory", "loghub.ingest.app:main", "--host", "0.0.0.0", "--port", "8080"]
