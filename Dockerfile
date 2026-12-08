FROM hashicorp/vault:1.20.4 AS vault-bin

FROM python:3.12-slim AS backend
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ backend/
COPY index.html style.css config.js funciones.js componente.js ./
COPY imagenes/ imagenes/
WORKDIR /app/backend
ENTRYPOINT ["python", "compose_runtime.py"]

FROM backend AS vault
COPY --from=vault-bin /bin/vault /usr/local/bin/vault

FROM nginx:alpine AS frontend
COPY frontend.conf /etc/nginx/conf.d/default.conf
COPY index.html style.css config.js funciones.js componente.js /usr/share/nginx/html/
COPY imagenes/ /usr/share/nginx/html/imagenes/
