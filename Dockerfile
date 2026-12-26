# pdf-probe with Tesseract and the MCP server, for scanning untrusted PDFs in a
# container (D-036).
#
#   docker run --rm --network none --read-only --tmpfs /tmp \
#     -v "$PWD:/work" ghcr.io/maximshilo/pdf-probe report.pdf -o report.md
#
# The release workflow builds it from the release's own attested wheel
# (--build-arg WHEEL=dist/<wheel>); without WHEEL the wheel is built from
# this checkout. It runs as a non-root user and writes only to /tmp and the
# output paths it is given, so it works with a read-only root.

ARG PYTHON=python:3.14-slim-trixie@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0

FROM ${PYTHON} AS build
ARG WHEEL=
WORKDIR /src
COPY . .
RUN if [ -z "$WHEEL" ]; then \
        pip install --no-cache-dir --root-user-action=ignore "build==1.6.1" \
        && PIP_CONSTRAINT=build-constraints.txt python -m build --wheel --outdir /wheels; \
    else \
        mkdir /wheels && cp "$WHEEL" /wheels/; \
    fi \
    && python -m venv /opt/pdf-probe \
    && /opt/pdf-probe/bin/pip install --no-cache-dir "$(echo /wheels/*.whl)[mcp]" \
    && /opt/pdf-probe/bin/pip uninstall --yes pip

FROM ${PYTHON}
# The base, pinned by digest: the weekly refresh (image-refresh.yml) compares
# it with the current one to decide whether to rebuild.
ARG PYTHON
RUN apt-get update \
    && apt-get install --yes --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --user-group --no-create-home --home-dir /nonexistent \
        --shell /usr/sbin/nologin probe
COPY --from=build /opt/pdf-probe /opt/pdf-probe
ENV PATH=/opt/pdf-probe/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
USER 10001:10001
WORKDIR /work
LABEL org.opencontainers.image.source="https://github.com/maximshilo/pdf-probe" \
      org.opencontainers.image.description="Turn PDFs into token-efficient Markdown for AI agents, containing only what a person would see: hidden and injected content is detected, explained and removed." \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.base.name="${PYTHON}"
ENTRYPOINT ["pdf-probe"]
CMD ["--help"]
