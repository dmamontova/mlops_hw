FROM python:3.12-slim AS build
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt
ENV PYTHONPATH=/install/lib/python3.12/site-packages
COPY app ./app
COPY scripts/download_model.py ./scripts/download_model.py
RUN python scripts/download_model.py

FROM python:3.12-slim
ARG MODEL_VERSION=1
ENV MODEL_VERSION=$MODEL_VERSION PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY --from=build /install /usr/local
COPY --from=build /app/artifacts ./artifacts
COPY app/model.py app/protocol.py app/__init__.py ./app/
COPY hw2/app/main.py hw2/app/feature_store.py ./app/
COPY hw2/populate_model.py ./populate_model.py
RUN useradd --uid 10001 --create-home app
USER 10001
EXPOSE 8000
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--workers","1","--timeout-graceful-shutdown","10"]
