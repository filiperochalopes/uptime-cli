FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY uptime_cli.py /app/uptime_cli.py

# Entry point para permitir:
# docker compose exec uptime httpbin
ENTRYPOINT ["python", "/app/uptime_cli.py"]