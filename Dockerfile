# Servidor web opcional (no es la aplicación de escritorio). Sin probar.
FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends default-jre-headless \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt requirements-web.txt ./
# pywebview no se usa en el servidor; se instala igual por requirements.txt (sin interfaz gráfica no molesta)
RUN pip install --no-cache-dir -r requirements-web.txt
COPY . .
ENV HOST=0.0.0.0 PORT=8000
EXPOSE 8000
USER nobody
CMD ["python", "app.py"]
