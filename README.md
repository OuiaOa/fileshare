# FileShare — Self-Hosted Encrypted File Transfer

**Send and receive files of any size, for free, forever. No cloud. No accounts. No data retention.**

FileShare is a self-hosted web application that lets you:
- **Upload files** directly to your server (any size, drag & drop, full folder support)
- **Share files** via one-time or time-limited encrypted links — files are encrypted at rest and auto-deleted

A free Cloudflare tunnel is included so anyone in the world can access your server immediately, without port forwarding or paid services.

---

## Features

### Upload Files Mode
- Drag & drop files and entire folder trees (any depth)
- No file size limits
- Chunked upload with automatic retry — survives slow/unreliable connections
- Preserves folder structure on the server
- Per-file and overall progress bars
- Optional file ownership change (UID/GID) via environment variables

### Share Files Mode
- Share one or multiple files via a **single secure link**
- Files **encrypted at rest** with AES (Fernet) — decryption key lives only in the URL, never on the server
- Flexible expiry: one-time (deletes after download) or 1 hour to 7 days
- One-time shares auto-delete 30 min after first access, or 24 hrs if never accessed
- 10 Mbps download rate limit to protect your upstream bandwidth
- Only 1 concurrent download at a time — others see a wait message with ETA
- Zero logging — no filenames, tokens, or metadata ever written to logs

---

## Quick Start (Docker)

```bash
git clone https://github.com/OuiaOa/fileshare.git
cd fileshare
docker compose up -d
docker compose logs -f  # Look for: Your URL: https://xxxx.trycloudflare.com
```

Share the URL — anyone can upload or download immediately.

---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `UPLOAD_FOLDER` | `/uploads` | Where uploaded files are stored (inside container) |
| `SHARE_FOLDER` | `/tmp/shares` | Temporary storage for encrypted share files |
| `CHOWN_UID` | `-1` | UID to set on uploaded files (`-1` = disabled) |
| `CHOWN_GID` | `-1` | GID to set on uploaded files (`-1` = disabled) |

### Custom Upload Path Example
```yaml
# docker-compose.yml
services:
  fileshare:
    build: .
    volumes:
      - /your/custom/path:/uploads
    environment:
      - UPLOAD_FOLDER=/uploads
      - CHOWN_UID=1000   # optional: set file ownership
      - CHOWN_GID=1000
```

Find your UID/GID: `id yourusername`

---

## Permanent URL via nginx

The built-in Cloudflare tunnel URL changes on restart. For a permanent URL:

**1. Expose port in docker-compose.yml:**
```yaml
ports:
  - "5000:5000"
```

**2. nginx config:**
```nginx
server {
    listen 80;
    server_name files.yourdomain.com;
    client_max_body_size 0;
    location / {
        proxy_pass http://localhost:5000;
        proxy_http_version 1.1;
        proxy_request_buffering off;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

**3. Add SSL:** `certbot --nginx -d files.yourdomain.com`

---

## Bare Metal (Without Docker)

```bash
git clone https://github.com/OuiaOa/fileshare.git
cd fileshare
pip install -r requirements.txt
export UPLOAD_FOLDER=/path/to/uploads
mkdir -p $UPLOAD_FOLDER
bash start.sh
```

---

## Security Notes

- **Share links contain the decryption key** — treat them like passwords. Anyone with the link can download the file until expiry.
- **No authentication on the upload endpoint** — designed to be access-controlled at the network/tunnel level. Do not expose to the public internet without additional access controls if you want to restrict who can upload.
- **Encrypted shares** are safe from server-side snooping — the key is only in the URL.
- **Upload mode files** are stored unencrypted — only share mode uses encryption at rest.
- **HTTPS** is enforced via Cloudflare tunnel, or your own SSL via nginx.
- **Zero logs** — no filenames, tokens, sizes, or access patterns are ever logged.
- **Path traversal protection** — all filenames sanitized with werkzeug `secure_filename()`.
- **Temp files** — share chunks and assembled files are cleaned up automatically after processing.

---

## How It Works

```
Upload mode:
Browser → [10MB chunks] → Server → Assembled → UPLOAD_FOLDER

Share mode (upload):
Browser → [10MB chunks] → Server → Assembled → Zipped (multi-file)
       → Fernet AES encrypted (4MB blocks) → /tmp/shares/<token>/
       → Key returned in URL to uploader (never stored on disk)

Share mode (download):
/get/<token>?k=<key> → Decrypt → Rate-limited stream → Browser
                     → Delete if one-time or expired
```

---

## License

MIT — free to use, modify, and distribute.
