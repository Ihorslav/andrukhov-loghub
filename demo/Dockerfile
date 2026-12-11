# syntax=docker/dockerfile:1.7
# Демо-сервіс використовує лише стандартну бібліотеку, тому фінальний образ — distroless:
# без оболонки, менеджера пакетів і root-користувача.

# ---------- етап 1: перевірка синтаксису та компіляція в байткод
FROM python:3.11-slim AS build
WORKDIR /app
COPY app.py .
RUN python -m py_compile app.py

# ---------- етап 2: distroless, користувач nonroot (uid 65532)
FROM gcr.io/distroless/python3-debian12:nonroot
LABEL org.opencontainers.image.title="loghub-demo" \
      org.opencontainers.image.source="https://github.com/Ihorslav/andrukhov-loghub"
WORKDIR /app
COPY --from=build /app/app.py .
USER 65532:65532
ENTRYPOINT ["python3", "-u", "app.py"]
