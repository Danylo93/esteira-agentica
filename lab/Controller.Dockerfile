FROM python:3.12-alpine
RUN apk upgrade --no-cache
WORKDIR /app
COPY --chown=10001:10001 agentic/ agentic/
USER 10001:10001
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python","-m","agentic","runtime"]
