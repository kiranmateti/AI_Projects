FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY pantry ./pantry
ENV PORT=8000
# One worker: the reply batcher keeps per-person buffers in memory.
CMD ["sh", "-c", "uvicorn pantry.main:app --host 0.0.0.0 --port ${PORT} --workers 1 --proxy-headers"]
