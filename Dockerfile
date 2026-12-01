FROM python:3.12-slim

ARG VERSION=dev
LABEL org.opencontainers.image.title="usage-board" \
      org.opencontainers.image.description="Self-hosted AI plan usage bars (Claude, ChatGPT, SuperGrok, GLM)" \
      org.opencontainers.image.source="https://github.com/deuts/usage-board" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="${VERSION}"

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app

# compose.yml runs it as the user that owns ./data and the secrets folder (APP_USER in .env)
USER 1000:1000
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"
CMD ["python", "-m", "app"]
