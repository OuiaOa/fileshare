# FileShare

A self-hosted, privacy-first file transfer tool. Send and receive large files directly from your own server — no cloud storage, no data retention, no logs.

## Features

- **Upload Files** — Drag & drop files or entire folders (any size, recursive folder support)
- **Share a File** — Upload once, get a secure encrypted link to send to anyone
- **Encrypted at rest** — Shared files are encrypted with a key embedded only in the URL
- **No logs** — Zero logging of filenames, metadata, or transfer details
- **Auto-delete** — Shared files deleted after download or when the link expires
- **Expiry options** — One-time download, or set expiry from 1 hour to 7 days
- **Built-in tunnel** — Uses Cloudflare Quick Tunnel for instant public access (free, no account needed)
- **10 Mbps rate limit** — Protects your upstream bandwidth during file sharing
- **Mobile friendly** — Works on any browser

## Quick Start

### Docker (recommended)

```bash
git clone https://github.com/YOUR_USERNAME/fileshare.git
cd fileshare
mkdir -p uploads
docker compose up
```

The public URL will be printed to the console on startup.

### Bare Linux

```bash
git clone https://github.com/YOUR_USERNAME/fileshare.git
cd fileshare
pip install -r requirements.txt
# Install cloudflared: https://developers.cloudflare.com/cloudflared/
bash start.sh
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `UPLOAD_FOLDER` | `/uploads` | Where uploaded files are saved |
| `SHARE_FOLDER` | `/tmp/shares` | Temporary storage for encrypted share files |
| `CHOWN_UID` | `-1` | UID to set on uploaded files (-1 = skip) |
| `CHOWN_GID` | `-1` | GID to set on uploaded files (-1 = skip) |

## nginx Reverse Proxy

To use with nginx instead of the built-in tunnel:

```nginx
server {
    listen 80;
    server_name files.yourdomain.com;
    client_max_body_size 0;

    location / {
        proxy_pass http://localhost:5000;
        proxy_request_buffering off;
        proxy_read_timeout 3600s;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

## Security Notes

- Shared files are encrypted using AES-128 (Fernet). The decryption key exists **only in the share URL** — never stored on disk
- Zero access logs — no filenames, tokens, or IP addresses are logged
- Files auto-delete after download (one-time mode) or after expiry
- The Upload Files mode stores files unencrypted in UPLOAD_FOLDER — secure your server accordingly

## License

MIT
