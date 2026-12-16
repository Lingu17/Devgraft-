FROM python:3.12-slim

LABEL org.opencontainers.image.title="devgraft" \
      org.opencontainers.image.description="Local AI gateway, dashboard, and MCP server" \
      org.opencontainers.image.source="https://github.com/Lingu17/Devgraft-" \
      org.opencontainers.image.licenses="MIT"

WORKDIR /opt/devgraft
COPY . /opt/devgraft
RUN pip install --no-cache-dir . && useradd -m -u 10001 devgraft \
    && mkdir -p /home/devgraft/.devgraft && chown -R devgraft:devgraft /home/devgraft

USER devgraft
ENV DEVGRAFT_ROOT=/opt/devgraft \
    DEVGRAFT_HOME=/home/devgraft/.devgraft \
    DEVGRAFT_NO_BROWSER=1 \
    DEVGRAFT_HOST=0.0.0.0
EXPOSE 20129

# The container boundary is the only thing between this port and the network, so publish it
# to loopback on the host: docker run -p 127.0.0.1:20129:20129 devgraft
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s \
    CMD python3 -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:20129/healthz',timeout=2).status==200 else 1)"

CMD ["devgraft", "serve", "--headless", "--port", "20129"]
