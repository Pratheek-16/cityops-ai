FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/opt/huggingface

WORKDIR /app

COPY . .
RUN python -m pip install --no-cache-dir \
    --timeout 300 \
    --retries 5 \
    --index-url https://download.pytorch.org/whl/cpu \
    --extra-index-url https://pypi.org/simple \
    "torch==2.16.0+cpu" \
    && python -m pip install --no-cache-dir --timeout 300 --retries 5 ".[runtime-ml]"

EXPOSE 8000

CMD ["uvicorn", "services.api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
