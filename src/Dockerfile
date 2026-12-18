FROM python:3.12-slim
# same versions as uv.lock, so the saved model loads
RUN pip install --no-cache-dir aiohttp==3.14.5 numpy==2.5.5 scikit-learn==1.9.1
ENV PYTHONUNBUFFERED=1
WORKDIR /app
COPY *.py .
COPY models/ models/
CMD ["python", "prototype.py"]
