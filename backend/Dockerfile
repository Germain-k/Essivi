FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY migrations ./migrations
COPY alembic.ini .

RUN useradd --system --uid 10001 appuser
USER appuser
EXPOSE 8000
# L'IP réelle du client (journal d'audit) n'est lue dans X-Forwarded-For que si la requête vient d'un
# proxy de confiance : définissez FORWARDED_ALLOW_IPS=<IP de votre reverse proxy> (défaut : 127.0.0.1).
CMD ["uvicorn", "app.main:app_factory", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
