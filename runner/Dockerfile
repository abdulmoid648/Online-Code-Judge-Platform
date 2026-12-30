# One image serves two roles:
#  * the runner service (runs as root only to reach the mounted Docker socket), and
#  * the sandbox image every untrusted run starts from (always as uid 65534, read-only, no network).
# Only the docker CLI binary is copied. Keep this tag current: Trivy scans that binary (docs/security-scanning.md).
FROM docker:29.10.2-cli AS dockercli

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN apt-get update \
    && apt-get install -y --no-install-recommends g++ nodejs \
    && rm -rf /var/lib/apt/lists/*
COPY --from=dockercli /usr/local/bin/docker /usr/local/bin/docker
COPY sandbox/launch.py /sandbox/launch.py
COPY service.py /runner/service.py
RUN chmod 0555 /sandbox /runner && chmod 0444 /sandbox/launch.py /runner/service.py
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=5s --retries=10 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://localhost:8080/health', timeout=4)"
CMD ["python3", "-I", "/runner/service.py"]
