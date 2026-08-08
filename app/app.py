import os, json, shutil, threading, time, uuid, zipfile, io
import base64 as b64lib
from pathlib import Path
from datetime import datetime
from flask import Flask, request, jsonify, render_template, Response, stream_with_context
from werkzeug.utils import secure_filename
from cryptography.fernet import Fernet
import logging

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = None

UPLOAD_FOLDER    = os.environ.get("UPLOAD_FOLDER", "/uploads")
SHARE_FOLDER     = os.environ.get("SHARE_FOLDER",  "/tmp/shares")
CHOWN_UID        = int(os.environ.get("CHOWN_UID", "-1"))
CHOWN_GID        = int(os.environ.get("CHOWN_GID", "-1"))
SHARE_MAX_BYTES  = 5 * 1024 * 1024 * 1024
SHARE_RATE_BYTES = 10 * 1_000_000 // 8
STREAM_CHUNK     = 256 * 1024
ENC_CHUNK        = 4 * 1024 * 1024

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
if CHOWN_UID >= 0 and CHOWN_GID >= 0:
    try: os.chown(UPLOAD_FOLDER, CHOWN_UID, CHOWN_GID)
    except: pass
os.makedirs(SHARE_FOLDER, exist_ok=True)
os.makedirs("/tmp/upload_chunks", exist_ok=True)
os.makedirs("/tmp/share_chunks", exist_ok=True)

logging.basicConfig(level=logging.ERROR)
logger = logging.getLogger(__name__)
download_lock = threading.Lock()
active_download = {}
def human_size(b):
    for u in ["B","KB","MB","GB","TB"]:
        if b < 1024: return f"{b:.1f} {u}"
        b /= 1024
    return f"{b:.1f} PB"

def chown_if_configured(path):
    if CHOWN_UID >= 0 and CHOWN_GID >= 0:
        try: os.chown(path, CHOWN_UID, CHOWN_GID)
        except: pass

def assemble_chunks(chunk_dir, dest_path):
    chunks = sorted([f for f in os.listdir(chunk_dir) if f.startswith("chunk_")])
    with open(dest_path, "wb") as out:
        for cf in chunks:
            with open(os.path.join(chunk_dir, cf), "rb") as inp:
                shutil.copyfileobj(inp, out)
    shutil.rmtree(chunk_dir, ignore_errors=True)

def secure_delete(path):
    try:
        if os.path.isdir(path): shutil.rmtree(path, ignore_errors=True)
        elif os.path.exists(path): os.remove(path)
    except: pass


def encrypt_file_to_path(src_path, dst_path, fernet):
    with open(src_path, "rb") as src, open(dst_path, "wb") as dst:
        while True:
            block = src.read(ENC_CHUNK)
            if not block: break
            enc_block = fernet.encrypt(block)
            dst.write(len(enc_block).to_bytes(4, "big") + enc_block)

def cleanup_expired_shares():
    while True:
        try:
            now = time.time()
            for entry in os.listdir(SHARE_FOLDER):
                share_dir = os.path.join(SHARE_FOLDER, entry)
                meta_path = os.path.join(share_dir, "m")
                if not os.path.isfile(meta_path): continue
                try:
                    with open(meta_path) as f: meta = json.load(f)
                    expires_at = meta.get("x")
                    if expires_at and now > expires_at:
                        secure_delete(share_dir)
                    elif meta.get("o") and meta.get("fa") and now > meta["fa"] + 1800:
                        secure_delete(share_dir)  # one-time: 30min after first access
                    elif meta.get("o") and not meta.get("fa") and now > os.path.getmtime(meta_path) + 86400:
                        secure_delete(share_dir)  # one-time: never accessed, delete after 24hrs
                except: pass
        except: pass
        time.sleep(300)

threading.Thread(target=cleanup_expired_shares, daemon=True).start()

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/upload/chunk", methods=["POST"])
def upload_chunk():
    try:
        upload_id         = request.form.get("upload_id")
        chunk_index       = int(request.form.get("chunk_index", 0))
        total_chunks      = int(request.form.get("total_chunks", 1))
        original_filename = request.form.get("filename", "upload")
        relative_path     = request.form.get("relative_path", "")
        if not upload_id: return jsonify({"error": "Missing upload_id"}), 400
        chunk_data = request.files.get("chunk")
        if not chunk_data: return jsonify({"error": "No chunk data"}), 400
        chunk_dir = os.path.join("/tmp/upload_chunks", upload_id)
        os.makedirs(chunk_dir, exist_ok=True)
        chunk_data.save(os.path.join(chunk_dir, f"chunk_{chunk_index:06d}"))
        received = len([f for f in os.listdir(chunk_dir) if f.startswith("chunk_")])
        if received < total_chunks:
            return jsonify({"status": "chunk_received", "received": received, "total": total_chunks})
        safe_name = secure_filename(original_filename) or "upload"
        if relative_path:
            parts = [secure_filename(p) for p in Path(os.path.normpath(relative_path)).parent.parts
                     if p not in ("",".","..")]
            dest_dir = os.path.join(UPLOAD_FOLDER, *parts) if parts else UPLOAD_FOLDER
            os.makedirs(dest_dir, exist_ok=True)
            chown_if_configured(dest_dir)
        else:
            dest_dir = UPLOAD_FOLDER
        final_path = os.path.join(dest_dir, safe_name)
        assemble_chunks(chunk_dir, final_path)
        chown_if_configured(final_path)
        sz = os.path.getsize(final_path)
        return jsonify({"status": "complete", "size_human": human_size(sz)})
    except Exception:
        logger.error("upload_chunk error", exc_info=True)
        return jsonify({"error": "Upload failed"}), 500

@app.route("/share/upload/chunk", methods=["POST"])
def share_upload_chunk():
    """Receive and assemble chunks for one file in a batch. Does NOT encrypt - /share/finalize does that."""
    try:
        upload_id         = request.form.get("upload_id")
        chunk_index       = int(request.form.get("chunk_index", 0))
        total_chunks      = int(request.form.get("total_chunks", 1))
        original_filename = request.form.get("filename", "file")
        file_index        = int(request.form.get("file_index", 0))
        declared_size     = int(request.form.get("file_size", 0))
        if declared_size > SHARE_MAX_BYTES:
            return jsonify({"error": f"File exceeds 5 GB limit ({human_size(declared_size)})"}), 413
        if not upload_id: return jsonify({"error": "Missing upload_id"}), 400
        chunk_data = request.files.get("chunk")
        if not chunk_data: return jsonify({"error": "No chunk data"}), 400
        # Save chunks in per-file subdirectory: /tmp/share_chunks/{upload_id}/{file_index}/
        file_chunk_dir = os.path.join("/tmp/share_chunks", upload_id, str(file_index))
        os.makedirs(file_chunk_dir, exist_ok=True)
        chunk_data.save(os.path.join(file_chunk_dir, f"chunk_{chunk_index:06d}"))
        received = len([f for f in os.listdir(file_chunk_dir) if f.startswith("chunk_")])
        if received < total_chunks:
            return jsonify({"status": "chunk_received", "received": received, "total": total_chunks})
        # All chunks received for this file - assemble it
        safe_name = secure_filename(original_filename) or "file"
        batch_dir = os.path.join("/tmp/share_chunks", upload_id)
        assembled_path = os.path.join(batch_dir, f"{file_index}__{safe_name}")
        assemble_chunks(file_chunk_dir, assembled_path)
        return jsonify({"status": "file_complete", "file_index": file_index})
    except Exception:
        logger.error("share_upload_chunk error", exc_info=True)
        return jsonify({"error": "Upload failed"}), 500

@app.route("/share/finalize", methods=["POST"])
def share_finalize():
    """After all files assembled, zip (if multi-file) and encrypt, return single share token."""
    try:
        data         = request.get_json(force=True)
        upload_id    = data.get("upload_id")
        filenames    = data.get("filenames", [])
        expiry_val   = str(data.get("expiry_hours", "24"))
        one_time     = data.get("one_time", False)
        if isinstance(one_time, str): one_time = one_time in ("1", "true", "True")
        if expiry_val == "0": one_time = True
        expiry_hours = 0 if one_time else max(1, min(168, int(expiry_val)))
        if not upload_id: return jsonify({"error": "Missing upload_id"}), 400
        if not filenames: return jsonify({"error": "No filenames provided"}), 400
        batch_dir = os.path.join("/tmp/share_chunks", upload_id)
        if not os.path.isdir(batch_dir):
            return jsonify({"error": "Upload session not found"}), 404
        assembled = []
        for i, fname in enumerate(filenames):
            safe_name = secure_filename(fname) or f"file{i}"
            path = os.path.join(batch_dir, f"{i}__{safe_name}")
            if not os.path.exists(path):
                return jsonify({"error": f"File {i} not found in upload session"}), 400
            assembled.append((safe_name, path))
        fernet_key = Fernet.generate_key()
        fernet     = Fernet(fernet_key)
        key_b64    = b64lib.urlsafe_b64encode(fernet_key).decode()
        token      = uuid.uuid4().hex
        share_dir  = os.path.join(SHARE_FOLDER, token)
        os.makedirs(share_dir, exist_ok=True)
        enc_path   = os.path.join(share_dir, "f")
        file_count = len(assembled)
        if file_count == 1:
            safe_name, src_path = assembled[0]
            enc_name   = fernet.encrypt(safe_name.encode()).decode()
            total_size = os.path.getsize(src_path)
            encrypt_file_to_path(src_path, enc_path, fernet)
        else:
            zip_path = os.path.join(batch_dir, "archive.zip")
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as zf:
                for safe_name, src_path in assembled:
                    zf.write(src_path, safe_name)
            display_label = "shared_files.zip"
            enc_name   = fernet.encrypt(display_label.encode()).decode()
            total_size = os.path.getsize(zip_path)
            encrypt_file_to_path(zip_path, enc_path, fernet)
        secure_delete(batch_dir)
        expires_at = (time.time() + expiry_hours * 3600) if not one_time else None
        enc_files = [fernet.encrypt(fn.encode()).decode() for fn, _ in assembled]
        meta = {"n": enc_name, "s": total_size, "x": expires_at, "o": one_time, "c": file_count, "fs": enc_files}
        with open(os.path.join(share_dir, "m"), "w") as f: json.dump(meta, f)
        return jsonify({"status": "complete", "token": token, "key": key_b64,
                        "size_human": human_size(total_size), "expiry_hours": expiry_hours,
                        "one_time": one_time})
    except Exception:
        logger.error("share_finalize error", exc_info=True)
        return jsonify({"error": "Finalize failed"}), 500

@app.route("/get/<token>")
def share_page(token):
    key_b64   = request.args.get("k", "")
    share_dir = os.path.join(SHARE_FOLDER, token)
    meta_path = os.path.join(share_dir, "m")
    if not os.path.exists(meta_path):
        return render_template("gone.html", reason="notfound"), 404
    with open(meta_path) as f: meta = json.load(f)
    expires_at = meta.get("x")
    if expires_at and time.time() > expires_at:
        secure_delete(share_dir)
        return render_template("gone.html", reason="expired"), 410
    filename_display = "file"
    if key_b64:
        try:
            raw_key = b64lib.urlsafe_b64decode(key_b64.encode())
            fernet  = Fernet(raw_key)
            filename_display = fernet.decrypt(meta["n"].encode()).decode()
        except: pass
    expires_dt = datetime.fromtimestamp(expires_at).strftime("%Y-%m-%d %H:%M") if expires_at else None
    # Record first access time for one-time shares (30-min auto-delete contingency)
    if meta.get("o") and not meta.get("fa"):
        meta["fa"] = time.time()
        try:
            with open(meta_path, "w") as mf: import json as _j; _j.dump(meta, mf)
        except: pass
    with download_lock:
        busy = bool(active_download)
        if busy:
            ad = list(active_download.values())[0]
            remaining = max(0, ad["total_size"] - ad["bytes_sent"])
            eta_secs  = int((remaining / SHARE_RATE_BYTES) * 1.05) + 10
            eta_mins  = max(1, round(eta_secs / 60))
        else:
            eta_mins = None
    # Decrypt file list if available
    file_list = []
    if key_b64 and meta.get("fs"):
        try:
            raw_key2 = b64lib.urlsafe_b64decode(key_b64.encode())
            fernet2  = Fernet(raw_key2)
            file_list = [fernet2.decrypt(fn.encode()).decode() for fn in meta["fs"]]
        except: pass
    return render_template("share.html", meta=meta, busy=busy, eta_mins=eta_mins,
                           human_size=human_size, expires_dt=expires_dt,
                           expires_ts=meta.get("x"),
                           filename_display=filename_display, token=token, key_param=key_b64,
                           file_list=file_list)

@app.route("/get/<token>/download")
def share_download(token):
    key_b64   = request.args.get("k", "")
    share_dir = os.path.join(SHARE_FOLDER, token)
    meta_path = os.path.join(share_dir, "m")
    if not os.path.exists(meta_path): return "File not found or already downloaded.", 404
    with open(meta_path) as f: meta = json.load(f)
    expires_at = meta.get("x")
    if expires_at and time.time() > expires_at:
        secure_delete(share_dir)
        return "This link has expired.", 410
    if not key_b64: return "Missing key.", 400
    try:
        raw_key  = b64lib.urlsafe_b64decode(key_b64.encode())
        fernet   = Fernet(raw_key)
        filename = fernet.decrypt(meta["n"].encode()).decode()
    except: return "Invalid key.", 400
    enc_path = os.path.join(share_dir, "f")
    if not os.path.exists(enc_path): return "File not found.", 404
    with download_lock:
        if active_download:
            ad = list(active_download.values())[0]
            remaining = max(0, ad["total_size"] - ad["bytes_sent"])
            eta_secs  = int((remaining / SHARE_RATE_BYTES) * 1.05) + 10
            eta_mins  = max(1, round(eta_secs / 60))
            return jsonify({"busy": True, "eta_mins": eta_mins,
                "message": f"Another download is in progress. Try again in about {eta_mins} minute(s)."}), 503
        dl_id = token
        active_download[dl_id] = {"start_time": time.time(), "bytes_sent": 0, "total_size": meta["s"]}
    def generate():
        try:
            with open(enc_path, "rb") as fh:
                while True:
                    size_bytes = fh.read(4)
                    if not size_bytes: break
                    block_size = int.from_bytes(size_bytes, "big")
                    enc_block  = fh.read(block_size)
                    if not enc_block: break
                    chunk_start = time.time()
                    data = fernet.decrypt(enc_block)
                    yield data
                    with download_lock:
                        if dl_id in active_download:
                            active_download[dl_id]["bytes_sent"] += len(data)
                    expected = len(data) / SHARE_RATE_BYTES
                    elapsed  = time.time() - chunk_start
                    if expected - elapsed > 0: time.sleep(expected - elapsed)
        finally:
            with download_lock: active_download.pop(dl_id, None)
            if meta.get("o", False):  # only delete if one-time; expiry-based handled by cleanup thread
                secure_delete(share_dir)
    return Response(stream_with_context(generate()),
        mimetype="application/octet-stream",
        headers={
            "Content-Disposition": "attachment; filename=" + chr(34) + filename + chr(34),
            "Content-Length": str(meta["s"]),
            "X-Accel-Buffering": "no"
        }
    )


@app.route("/get/<token>/file/<path:filename>")
def share_download_file(token, filename):
    """Download one file out of a share. For a multi-file share the encrypted blob is
    a ZIP_STORED archive and this extracts one member; for a single-file share the
    blob IS the file (never zipped) - that case used to be sent through zipfile
    unconditionally and crashed with BadZipFile every time this route was hit for a
    single-file share. A bad member name in a real multi-file archive crashed the
    same way with an uncaught KeyError. Both are now handled. This route also
    previously bypassed the app's single-concurrent-download lock and bandwidth
    throttle entirely (unlike /download) and sent no Content-Length - fixed below to
    match the same pattern /download uses.
    """
    key_b64   = request.args.get("k", "")
    share_dir = os.path.join(SHARE_FOLDER, token)
    meta_path = os.path.join(share_dir, "m")
    if not os.path.exists(meta_path):
        return render_template("gone.html", reason="notfound"), 404
    with open(meta_path) as f: meta = json.load(f)
    expires_at = meta.get("x")
    if expires_at and time.time() > expires_at:
        secure_delete(share_dir)
        return render_template("gone.html", reason="expired"), 410
    if not key_b64:
        return "Missing key", 400
    try:
        raw_key = b64lib.urlsafe_b64decode(key_b64.encode())
        fernet  = Fernet(raw_key)
    except Exception:
        return "Invalid key", 400
    enc_path = os.path.join(share_dir, "f")
    if not os.path.exists(enc_path):
        return render_template("gone.html", reason="notfound"), 404

    with download_lock:
        if active_download:
            ad = list(active_download.values())[0]
            remaining = max(0, ad["total_size"] - ad["bytes_sent"])
            eta_secs  = int((remaining / SHARE_RATE_BYTES) * 1.05) + 10
            eta_mins  = max(1, round(eta_secs / 60))
            return jsonify({"busy": True, "eta_mins": eta_mins,
                "message": f"Another download is in progress. Try again in about {eta_mins} minute(s)."}), 503
        dl_id = token + ":" + filename
        # meta["s"] is a placeholder estimate for the busy-ETA of a request that
        # arrives in the brief window before the real (per-member) size is known.
        active_download[dl_id] = {"start_time": time.time(), "bytes_sent": 0, "total_size": meta["s"]}

    def cleanup():
        with download_lock: active_download.pop(dl_id, None)

    file_count = meta.get("c", 1)
    if file_count <= 1:
        # Not a zip archive - the share itself IS the single file. Serve it
        # directly, streaming block-by-block exactly like /download does, rather
        # than handing it to zipfile (which is what crashed unconditionally here).
        try:
            actual_name = fernet.decrypt(meta["n"].encode()).decode()
        except Exception:
            cleanup()
            return "Invalid key", 400
        if filename != actual_name:
            cleanup()
            return render_template("gone.html", reason="notfound"), 404
        total_size = meta["s"]
        active_download[dl_id]["total_size"] = total_size
        def generate():
            try:
                with open(enc_path, "rb") as fh:
                    while True:
                        size_bytes = fh.read(4)
                        if not size_bytes: break
                        block_size = int.from_bytes(size_bytes, "big")
                        enc_block  = fh.read(block_size)
                        if not enc_block: break
                        chunk_start = time.time()
                        data = fernet.decrypt(enc_block)
                        yield data
                        with download_lock:
                            if dl_id in active_download:
                                active_download[dl_id]["bytes_sent"] += len(data)
                        expected = len(data) / SHARE_RATE_BYTES
                        elapsed  = time.time() - chunk_start
                        if expected - elapsed > 0: time.sleep(expected - elapsed)
            finally:
                cleanup()
        safe_name = os.path.basename(actual_name)
        return Response(stream_with_context(generate()),
            mimetype="application/octet-stream",
            headers={
                "Content-Disposition": "attachment; filename=" + chr(34) + safe_name + chr(34),
                "Content-Length": str(total_size),
                "X-Accel-Buffering": "no",
            }
        )

    # Multi-file share: the blob is an encrypted ZIP_STORED archive. The custom
    # block encryption format has no random access, so finding one member and its
    # size unavoidably means decrypting the whole archive first - bounded by
    # SHARE_MAX_BYTES. (A storage format with random access would remove this, but
    # that's a bigger change than a bug fix.)
    try:
        buf = io.BytesIO()
        with open(enc_path, "rb") as ef:
            while True:
                lb = ef.read(4)
                if len(lb) < 4: break
                block_len = int.from_bytes(lb, "big")
                enc_block = ef.read(block_len)
                if not enc_block: break
                buf.write(fernet.decrypt(enc_block))
        buf.seek(0)
        zf = zipfile.ZipFile(buf, "r")
        info = zf.getinfo(filename)  # KeyError if this member isn't in the archive
    except KeyError:
        cleanup()
        return render_template("gone.html", reason="notfound"), 404
    except Exception:
        cleanup()
        logger.error("share_download_file decrypt/zip error", exc_info=True)
        return "Invalid key", 400

    total_size = info.file_size
    active_download[dl_id]["total_size"] = total_size

    def generate():
        try:
            with zf.open(filename) as zf_file:
                while True:
                    chunk_start = time.time()
                    data = zf_file.read(STREAM_CHUNK)
                    if not data: break
                    yield data
                    with download_lock:
                        if dl_id in active_download:
                            active_download[dl_id]["bytes_sent"] += len(data)
                    expected = len(data) / SHARE_RATE_BYTES
                    elapsed  = time.time() - chunk_start
                    if expected - elapsed > 0: time.sleep(expected - elapsed)
        finally:
            zf.close()
            cleanup()
    safe_name = os.path.basename(filename)
    return Response(stream_with_context(generate()),
        mimetype="application/octet-stream",
        headers={
            "Content-Disposition": "attachment; filename=" + chr(34) + safe_name + chr(34),
            "Content-Length": str(total_size),
            "X-Accel-Buffering": "no",
        }
    )


@app.route("/health")
def health():
    return jsonify({"status": "ok", "upload_folder": UPLOAD_FOLDER})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
