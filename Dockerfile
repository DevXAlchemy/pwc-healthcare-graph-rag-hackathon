FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HF_HOME=/models
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt && python -c "from sentence_transformers import SentenceTransformer as S; S('BAAI/bge-base-en-v1.5')"
COPY src ./src
COPY scripts ./scripts
COPY data/synthetic ./data/synthetic
RUN python -m src.ingestion.run --no-llm
EXPOSE 8000
CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
