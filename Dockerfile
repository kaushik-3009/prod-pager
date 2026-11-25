# syntax=docker/dockerfile:1.7
# Pager: the investigation agent and `pager serve`, plus kubectl for the Kubernetes tools.
#
#   docker build -t pager .
#   docker run --rm -p 8085:8085 -v $PWD/pager.toml:/etc/pager/pager.toml:ro \
#     -e PAGER_SERVER_TOKEN=... -e OPENROUTER_API_KEY=... pager
#
# Behind a TLS-inspecting proxy, pass its CA so pip can verify PyPI:
#   docker build --secret id=ca,src=/path/to/ca.pem -t pager .

FROM registry.k8s.io/kubectl:v1.34.1 AS kubectl

FROM python:3.12-slim AS build
WORKDIR /src
COPY pyproject.toml LICENSE ./
COPY agent/pageragent agent/pageragent
COPY bench/pagerbench bench/pagerbench
COPY bench/pagerops bench/pagerops
RUN --mount=type=secret,id=ca,required=false \
    if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; \
    pip wheel --no-cache-dir --wheel-dir /wheels .

FROM python:3.12-slim
LABEL org.opencontainers.image.title="pager" \
      org.opencontainers.image.description="An on-call agent that investigates alerts with read-only tools and cites its evidence" \
      org.opencontainers.image.licenses="MIT"
COPY --from=kubectl /bin/kubectl /usr/local/bin/kubectl
RUN --mount=type=bind,from=build,source=/wheels,target=/wheels \
    pip install --no-cache-dir --no-index --find-links /wheels pager \
    && useradd --create-home --uid 10001 pager
USER pager
WORKDIR /home/pager
ENV PYTHONUNBUFFERED=1
EXPOSE 8085
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8085/healthz', timeout=3).status == 200 else 1)"
ENTRYPOINT ["pager"]
CMD ["serve", "--config", "/etc/pager/pager.toml"]
