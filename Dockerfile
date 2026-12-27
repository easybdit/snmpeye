# SNMPeye server image. Python standard library only, plus the net-snmp client tools.
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends snmp \
 && rm -rf /var/lib/apt/lists/*

# Upgrade pip in the base image so its published advisories do not stay in the image.
RUN python -m pip install --no-cache-dir --upgrade pip \
 && rm -rf /root/.cache

RUN useradd --system --uid 10001 --home /app --shell /usr/sbin/nologin snmpeye

WORKDIR /app
COPY snmpeye/ /app/snmpeye/
# The web UI is served from /app/ui (the server finds it next to the package).
COPY ui/ /app/ui/
ENV PYTHONPATH=/app \
    PYTHONUNBUFFERED=1

USER snmpeye
EXPOSE 9810

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:9810/healthz', timeout=4).status == 200 else 1)"

ENTRYPOINT ["python", "-m", "snmpeye"]
CMD ["serve", "-c", "/config/snmpeye.toml"]
