FROM python:3.13-slim-trixie

WORKDIR /app
ENV CASE_COMPANION_MCP_ONLY=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
COPY static/ ./static/
COPY data/ ./data/
COPY vendor/ ./vendor/

USER 10001
CMD ["python", "hosted.py"]
