FROM python:3.12-alpine
RUN adduser -D -u 10001 appuser && mkdir -p /work/markers && chown -R appuser /work
WORKDIR /app
COPY runner/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY common/httpkit.py runner/app/ ./
COPY runner/workflows ./workflows
COPY runner/trust ./trust
ENV PYTHONUNBUFFERED=1
USER appuser
CMD ["python3", "main.py"]
