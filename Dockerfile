FROM python:3.13-slim-trixie

RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl libgomp1 libssl3t64 \
    && rm -rf /var/lib/apt/lists/*

RUN mkdir -p /opt/llama /opt/models \
    && curl -fsSL --retry 2 https://github.com/ggml-org/llama.cpp/releases/download/b13649/llama-b13649-bin-ubuntu-x64.tar.gz -o /tmp/llama.tar.gz \
    && echo '38bfe6d8a6bd08f954b5b823269228d437b2a45d6aacc37ebde9e029a805bbd1  /tmp/llama.tar.gz' | sha256sum -c - \
    && tar -xzf /tmp/llama.tar.gz --strip-components=1 -C /opt/llama \
    && rm /tmp/llama.tar.gz \
    && /opt/llama/llama-server --version

RUN curl -fsSL --retry 2 https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_k_m.gguf \
      -o /opt/models/qwen2.5-0.5b-instruct-q4_k_m.gguf \
    && echo '74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db  /opt/models/qwen2.5-0.5b-instruct-q4_k_m.gguf' | sha256sum -c - \
    && curl -fsSL https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/LICENSE -o /opt/models/LICENSE

WORKDIR /app
ENV CASE_COMPANION_LOCAL_TIMELINE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
COPY static/ ./static/
COPY data/ ./data/
COPY vendor/ ./vendor/

USER 10001
CMD ["python", "hosted.py"]
