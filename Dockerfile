FROM node:22-slim AS web
WORKDIR /w
COPY frontend/ .
RUN npm install && npm run build

FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend backend
COPY --from=web /w/dist frontend/dist
RUN useradd -m app && mkdir var && chown app var
USER app
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn qai.main:app --app-dir backend --host 0.0.0.0 --port ${PORT:-8000}"]
