FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/opt/huggingface

WORKDIR /app

# Create non-root runtime user (N5)
RUN useradd --create-home --shell /bin/bash cityops \
    && mkdir -p /opt/huggingface /app/data \
    && chown -R cityops:cityops /opt/huggingface /app/data

# Copy dependency manifest first so source edits do not reinstall torch (N5)
COPY pyproject.toml README.md ./
RUN python -m pip install --no-cache-dir \
    --timeout 300 \
    --retries 5 \
    --index-url https://download.pytorch.org/whl/cpu \
    --extra-index-url https://pypi.org/simple \
    "torch>=2.5,<2.7" \
    && python -m pip install --no-cache-dir --timeout 300 --retries 5 ".[runtime-ml]"

COPY --chown=cityops:cityops . .
RUN python -m pip install --no-cache-dir --no-deps .

USER cityops

EXPOSE 8000

CMD ["uvicorn", "services.api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=172.28.0.10"]
