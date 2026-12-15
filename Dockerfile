FROM python:3.12-slim AS wheels
COPY requirements-detector.lock /tmp/requirements-detector.lock
RUN python -m pip install --disable-pip-version-check --no-cache-dir \
    --require-hashes --only-binary=:all: --no-deps --target /opt/detector \
    -r /tmp/requirements-detector.lock

FROM python:3.12-slim
LABEL org.opencontainers.image.source="https://github.com/najeebulhussan/ai-endpoint-sec-gate"
ENV PYTHONPATH=/opt/detector PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp AIGATE_OUT=/reports
WORKDIR /opt/gate
COPY --from=wheels /opt/detector /opt/detector
COPY aigate/ ./aigate/
RUN mkdir /reports && chown 65532:65532 /reports
USER 65532:65532
ENTRYPOINT ["python", "-m", "aigate"]
CMD ["demo", "--out", "/reports"]
