# Une seule image pour tous les services Python (iot_sim, detecteur, agent, cloud, entrainement)
FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
# heure de Tunis dans les logs (sinon UTC)
ENV TZ=Africa/Tunis
COPY requirements.txt .
RUN pip install --no-cache-dir --default-timeout=120 --retries 10 -r requirements.txt
COPY *.py .
