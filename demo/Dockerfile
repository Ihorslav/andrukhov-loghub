FROM python:3.12-slim
RUN useradd -r -u 10001 app
WORKDIR /app
COPY app.py .
USER app
CMD ["python", "-u", "app.py"]
