FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
ENV PYTHONPATH=/app
COPY . .
RUN pip install --no-cache-dir .
CMD ["uvicorn","codeatlas.api:app","--host","0.0.0.0"]
