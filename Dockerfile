FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PROXY_HOST=0.0.0.0 \
    PROXY_PORT=8080

WORKDIR /app
COPY proxy.py /app/proxy.py

RUN useradd --system --uid 10001 --no-create-home proxyuser
USER 10001:10001
EXPOSE 8080

ENTRYPOINT ["python", "/app/proxy.py"]
