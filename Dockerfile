FROM python:3.11-slim

RUN apt-get update && apt-get install -y curl wget && rm -rf /var/lib/apt/lists/*

# Install cloudflared
RUN wget -q https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 \
    -O /usr/local/bin/cloudflared && chmod +x /usr/local/bin/cloudflared

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ .

RUN mkdir -p /uploads /tmp/shares /tmp/upload_chunks /tmp/share_chunks

ENV UPLOAD_FOLDER=/uploads
ENV SHARE_FOLDER=/tmp/shares
ENV CHOWN_UID=-1
ENV CHOWN_GID=-1

EXPOSE 5000

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

VOLUME ["/uploads"]

ENTRYPOINT ["/entrypoint.sh"]
