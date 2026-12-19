FROM python:3.11-slim
ARG FININTEL_EXTRAS=postgres
WORKDIR /app
COPY pyproject.toml README.md LICENSE requirements-tested.txt ./
COPY src ./src
COPY configs ./configs
COPY scripts/download_ocr.py ./scripts/download_ocr.py
RUN pip install --no-cache-dir -c requirements-tested.txt ".[${FININTEL_EXTRAS}]"
RUN python scripts/download_ocr.py --output /opt/tessdata
RUN useradd --create-home app && mkdir -p /app/data && chown -R app:app /app
USER app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENV TESSDATA_PREFIX=/opt/tessdata
EXPOSE 8000
CMD ["finintel", "serve", "--host", "0.0.0.0", "--port", "8000"]
