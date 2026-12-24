FROM python:3.12-alpine
RUN apk upgrade --no-cache
WORKDIR /app
COPY --chown=10001:10001 server.py .
USER 10001:10001
EXPOSE 8080
CMD ["python","-B","-u","server.py"]
