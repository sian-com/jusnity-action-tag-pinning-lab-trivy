FROM python:3.12-alpine
RUN adduser -D -u 10001 appuser
WORKDIR /app
COPY common/httpkit.py registry/ ./
ENV PYTHONUNBUFFERED=1
USER appuser
CMD ["python3", "app.py"]
