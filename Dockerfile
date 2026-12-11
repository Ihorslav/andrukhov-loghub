# syntax=docker/dockerfile:1.7
# Один образ для трьох сервісів платформи (ingest / query / alert); сервіс обирається командою запуску.
# Багатоетапне збирання: інструменти збирання й кеш pip лишаються в етапі build, у фінальний образ
# потрапляє лише готове віртуальне середовище.
ARG PYTHON_IMAGE=python:3.12-slim

# ---------- етап 1: збирання залежностей і пакета
FROM ${PYTHON_IMAGE} AS build
ENV PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

# 1) Шар залежностей: інвалідується лише при зміні pyproject.toml, а не при кожній зміні коду
COPY pyproject.toml .
RUN --mount=type=cache,target=/root/.cache/pip \
    python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml','rb'))['project']['dependencies']))" \
        > requirements.txt \
 && pip install -r requirements.txt

# 2) Шар коду: перебудовується при зміні src/, залежності беруться з кешу попереднього шару
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --no-deps . \
 && pip uninstall -y pip

# ---------- етап 2: мінімальний образ виконання
FROM ${PYTHON_IMAGE} AS runtime
ARG VERSION=0.1.0
ARG VCS_REF=unknown
LABEL org.opencontainers.image.title="loghub-platform" \
      org.opencontainers.image.description="LogHub: ingest-, query-, alert-service" \
      org.opencontainers.image.source="https://github.com/Ihorslav/andrukhov-loghub" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${VCS_REF}"

# Оновлення пакетів базового образу (закриває CVE з наявними виправленнями), прибирання pip,
# створення непривілейованого користувача і каталогу для спулу/стану — одним шаром
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip uninstall -y pip setuptools wheel || true \
 && useradd --system --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin loghub \
 && install -d -o loghub -g loghub /var/lib/loghub

COPY --from=build /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER 10001:10001
EXPOSE 8080
CMD ["uvicorn", "--factory", "loghub.ingest.app:main", "--host", "0.0.0.0", "--port", "8080"]
