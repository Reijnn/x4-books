FROM python:3.13-slim
RUN pip install --no-cache-dir pillow==13.0.0 lxml==6.2.1
WORKDIR /app
COPY crosspoint crosspoint
COPY sync.py test_sync.py ./
CMD ["python", "-u", "sync.py"]
