FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONHASHSEED=0 OPENBLAS_NUM_THREADS=1
RUN apt-get update && apt-get install --no-install-recommends -y tesseract-ocr tesseract-ocr-eng fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* && groupadd -g 10001 anveshan \
    && useradd --uid 10001 --gid 10001 --no-create-home anveshan
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn==23.0.0
COPY README.md LICENSE pyproject.toml config.json ./
COPY models ./models
COPY src ./src
RUN pip install --no-cache-dir --no-deps .
ENV ANVESHAN_DATA=/case ANVESHAN_MODEL=/app/models/synthetic.json ANVESHAN_AUDIT=/audit/audit.jsonl
RUN mkdir /audit && chown 10001:10001 /audit
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --start-period=120s --interval=30s --timeout=5s \
    CMD ["python","-c","import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3).close()"]
CMD ["gunicorn","--bind","0.0.0.0:8000","--workers","1","--threads","3","--timeout","180","anveshan.server:from_env()"]
