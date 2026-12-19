FROM python:3.11-slim
ARG FININTEL_EXTRAS=postgres
WORKDIR /app
COPY pyproject.toml README.md LICENSE requirements-tested.txt ./
COPY src ./src
COPY configs ./configs
COPY scripts/download_ocr.py scripts/bootstrap_demo.py scripts/fetch_demo_pdf.py ./scripts/
RUN pip install --no-cache-dir -c requirements-tested.txt ".[${FININTEL_EXTRAS}]"
RUN python scripts/download_ocr.py --output /opt/tessdata
# Built-in demo: the prebuilt Microsoft 2023 index, plus the original PDF for citation links.
# A failed PDF download does not stop the build; answers still work without it.
COPY deploy/microsoft-2023.json deploy/pdf-paths.json ./data/index/
RUN python scripts/fetch_demo_pdf.py || echo "Demo PDF download failed; citation links will be unavailable"
RUN useradd --create-home app && mkdir -p /app/data && chown -R app:app /app
USER app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENV TESSDATA_PREFIX=/opt/tessdata
EXPOSE 8000
# Hosts such as Render set PORT; local Docker and Compose use 8000.
CMD ["sh", "-c", "exec finintel serve --host 0.0.0.0 --port ${PORT:-8000}"]
