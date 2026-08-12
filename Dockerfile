ARG PYTHON_IMAGE=python:3.13-slim
FROM ${PYTHON_IMAGE}

LABEL org.opencontainers.image.title="ChaseGameCore" \
      org.opencontainers.image.description="Independent cross-platform chase research simulator" \
      org.opencontainers.image.licenses="MIT"

WORKDIR /app
COPY src ./src
COPY LICENSE /licenses/ChaseGameCore-MIT.txt

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

EXPOSE 8080
USER 65532:65532
ENTRYPOINT ["python", "-m", "chase_gamecore"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8080"]
