# Interface
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Application
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
COPY --from=web /web/dist ./frontend/dist
# Everything the app writes lives in one volume; the image itself holds no contracts and no keys.
ENV LEGALLENS_DATA_DIR=/state/data UPLOAD_DIR=/state/uploads REPORTS_DIR=/state/reports LEGALLENS_DB=/state/lexigraph.db HOST=0.0.0.0 PORT=8000
RUN useradd --create-home --uid 10001 app && mkdir /state && chown app /state
USER app
VOLUME /state
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"
CMD ["python", "main.py"]
