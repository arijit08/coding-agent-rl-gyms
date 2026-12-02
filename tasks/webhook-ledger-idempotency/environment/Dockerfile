FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    bash \
    sqlite3 \
    git \
    jq \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir pytest==8.2.2

COPY app/ /app/
RUN python3 /app/init_db.py

CMD ["/bin/bash"]
