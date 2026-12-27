# SNMPeye server image. Python standard library only, on Alpine to keep the image small.
# SNMP v1 and v2c are built in. Only SNMPv3 needs the net-snmp tools:
#   docker build --build-arg SNMPV3=1 .
FROM python:3.14-alpine

ARG SNMPV3=0
RUN apk upgrade --no-cache \
 && if [ "$SNMPV3" = 1 ]; then apk add --no-cache net-snmp-tools; fi \
 && python -m pip uninstall -y pip \
 && adduser -S -D -H -u 10001 -h /app -s /sbin/nologin snmpeye \
 && install -d -m 0750 -o snmpeye /data

WORKDIR /app
COPY snmpeye/ /app/snmpeye/
# The web UI is served from /app/ui (the server finds it next to the package).
COPY ui/ /app/ui/
ENV PYTHONPATH=/app \
    PYTHONUNBUFFERED=1

VOLUME /data
USER snmpeye
EXPOSE 9810

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:9810/healthz', timeout=4).status == 200 else 1)"

ENTRYPOINT ["python", "-m", "snmpeye"]
CMD ["serve", "-c", "/config/snmpeye.toml"]
