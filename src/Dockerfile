FROM python:3.12-slim
RUN pip install --no-cache-dir aiohttp==3.14.5
ENV PYTHONUNBUFFERED=1
WORKDIR /app
COPY *.py .
CMD ["python", "proxy.py"]
