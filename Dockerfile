FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ src/
COPY data/docs/ data/docs/
COPY data/seed_db.py data/seed_db.py

ENV PYTHONPATH=/app/src \
    KMCP_TRANSPORT=streamable-http \
    KMCP_HOST=0.0.0.0 \
    KMCP_PORT=8000

# Build demo DB and vector index at image build time
RUN python data/seed_db.py && python -m knowledge_mcp.ingest || true

EXPOSE 8000
CMD ["python", "-m", "knowledge_mcp.server"]
