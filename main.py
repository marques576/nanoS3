import os, json, time, hashlib
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import unquote
from xml.sax.saxutils import escape

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
os.makedirs(DATA_DIR, exist_ok=True)


def _path(bucket, key=""):
    """Resolve a safe filesystem path for a bucket/key."""
    base = os.path.join(DATA_DIR, bucket)
    if not key:
        return base
    return os.path.join(base, key)


def _xml_wrap(tag, inner):
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<{tag} xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
        f"{inner}</{tag}>"
    )


def _ts(epoch):
    """Format epoch as ISO-8601 UTC string."""
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(epoch))


class Handler(BaseHTTPRequestHandler):
    server_version = "nanoS3"

    def _parts(self):
        """Return (bucket, key) from the URL path."""
        p = unquote(self.path).strip("/").split("/", 1)
        bucket = p[0] if p else ""
        key = p[1] if len(p) > 1 else ""
        return bucket, key

    def _xml(self, code, body):
        encoded = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/xml")
        self.send_header("Content-Length", len(encoded))
        self.end_headers()
        self.wfile.write(encoded)

    def _err(self, code, err_code, msg, resource=""):
        body = _xml_wrap(
            "Error",
            f"<Code>{escape(err_code)}</Code>"
            f"<Message>{escape(msg)}</Message>"
            f"<Resource>{escape(resource)}</Resource>",
        )
        self._xml(code, body)

    def do_PUT(self):
        bucket, key = self._parts()
        if not bucket:
            return self._err(400, "InvalidBucketName", "Bucket name required")

        if not key:
            os.makedirs(_path(bucket), exist_ok=True)
            self.send_response(200)
            self.send_header("Location", f"/{bucket}")
            self.send_header("Content-Length", 0)
            self.end_headers()
            return

        if not os.path.isdir(_path(bucket)):
            return self._err(
                404,
                "NoSuchBucket",
                f"The specified bucket does not exist",
                f"/{bucket}",
            )

        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length)

        fpath = _path(bucket, key)
        os.makedirs(os.path.dirname(fpath), exist_ok=True)

        md5 = hashlib.md5(body).hexdigest()
        with open(fpath, "wb") as f:
            f.write(body)

        meta = {
            "key": key,
            "size": length,
            "md5": md5,
            "content_type": self.headers.get(
                "Content-Type", "application/octet-stream"
            ),
            "created": time.time(),
        }
        with open(fpath + ".meta", "w") as f:
            json.dump(meta, f)

        self.send_response(200)
        self.send_header("ETag", f'"{md5}"')
        self.send_header("Content-Length", 0)
        self.end_headers()

    def do_GET(self):
        bucket, key = self._parts()

        if not bucket:
            buckets = [
                d
                for d in os.listdir(DATA_DIR)
                if os.path.isdir(os.path.join(DATA_DIR, d))
            ]
            inner = "<Owner><ID>nanoS3</ID><DisplayName>nanoS3</DisplayName></Owner><Buckets>"
            for b in buckets:
                ctime = os.path.getctime(os.path.join(DATA_DIR, b))
                inner += (
                    f"<Bucket>"
                    f"<Name>{escape(b)}</Name>"
                    f"<CreationDate>{_ts(ctime)}</CreationDate>"
                    f"</Bucket>"
                )
            inner += "</Buckets>"
            return self._xml(200, _xml_wrap("ListAllMyBucketsResult", inner))

        if not os.path.isdir(_path(bucket)):
            return self._err(
                404, "NoSuchBucket", "The specified bucket does not exist", f"/{bucket}"
            )

        if not key:

            objects = []
            root = _path(bucket)
            for dirpath, _, filenames in os.walk(root):
                for fn in filenames:
                    if fn.endswith(".meta"):
                        continue
                    full = os.path.join(dirpath, fn)
                    rel = os.path.relpath(full, root)
                    size = os.path.getsize(full)
                    mtime = os.path.getmtime(full)
                    md5 = ""
                    meta_path = full + ".meta"
                    if os.path.exists(meta_path):
                        with open(meta_path) as f:
                            md5 = json.load(f).get("md5", "")
                    objects.append(
                        {"key": rel, "size": size, "mtime": mtime, "md5": md5}
                    )

            inner = (
                f"<Name>{escape(bucket)}</Name>"
                f"<Prefix></Prefix>"
                f"<MaxKeys>1000</MaxKeys>"
                f"<IsTruncated>false</IsTruncated>"
            )
            for obj in objects:
                inner += (
                    f"<Contents>"
                    f"<Key>{escape(obj['key'])}</Key>"
                    f"<LastModified>{_ts(obj['mtime'])}</LastModified>"
                    f"<ETag>\"{obj['md5']}\"</ETag>"
                    f"<Size>{obj['size']}</Size>"
                    f"<StorageClass>STANDARD</StorageClass>"
                    f"</Contents>"
                )
            return self._xml(200, _xml_wrap("ListBucketResult", inner))

        fpath = _path(bucket, key)
        if not os.path.isfile(fpath):
            return self._err(
                404,
                "NoSuchKey",
                "The specified key does not exist.",
                f"/{bucket}/{key}",
            )

        ct = "application/octet-stream"
        md5 = ""
        meta_path = fpath + ".meta"
        if os.path.exists(meta_path):
            with open(meta_path) as f:
                m = json.load(f)
                ct = m.get("content_type", ct)
                md5 = m.get("md5", "")

        with open(fpath, "rb") as f:
            data = f.read()

        self.send_response(200)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", len(data))
        if md5:
            self.send_header("ETag", f'"{md5}"')
        self.end_headers()
        self.wfile.write(data)

    def do_HEAD(self):
        bucket, key = self._parts()
        if not bucket:
            self.send_response(400)
            self.end_headers()
            return

        if not key:
            if os.path.isdir(_path(bucket)):
                self.send_response(200)
            else:
                self.send_response(404)
            self.end_headers()
            return

        fpath = _path(bucket, key)
        if not os.path.isfile(fpath):
            self.send_response(404)
            self.end_headers()
            return

        ct = "application/octet-stream"
        md5 = ""
        meta_path = fpath + ".meta"
        if os.path.exists(meta_path):
            with open(meta_path) as f:
                m = json.load(f)
                ct = m.get("content_type", ct)
                md5 = m.get("md5", "")

        size = os.path.getsize(fpath)
        self.send_response(200)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", size)
        if md5:
            self.send_header("ETag", f'"{md5}"')
        self.end_headers()

    def do_DELETE(self):
        bucket, key = self._parts()
        if not bucket:
            return self._err(400, "InvalidBucketName", "Bucket name required")

        if key:
            fpath = _path(bucket, key)
            if not os.path.isfile(fpath):
                return self._err(
                    404,
                    "NoSuchKey",
                    "The specified key does not exist.",
                    f"/{bucket}/{key}",
                )
            os.remove(fpath)
            meta = fpath + ".meta"
            if os.path.exists(meta):
                os.remove(meta)
            self.send_response(204)
            self.send_header("Content-Length", 0)
            self.end_headers()
            return

        bpath = _path(bucket)
        if not os.path.isdir(bpath):
            return self._err(
                404, "NoSuchBucket", "The specified bucket does not exist", f"/{bucket}"
            )
        remaining = [f for f in os.listdir(bpath) if not f.endswith(".meta")]
        if remaining:
            return self._err(
                409,
                "BucketNotEmpty",
                "The bucket you tried to delete is not empty",
                f"/{bucket}",
            )

        for f in os.listdir(bpath):
            os.remove(os.path.join(bpath, f))
        os.rmdir(bpath)
        self.send_response(204)
        self.send_header("Content-Length", 0)
        self.end_headers()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 9000))
    server = HTTPServer(("0.0.0.0", port), Handler)
    print(f"nanoS3 listening on http://0.0.0.0:{port}")
    server.serve_forever()
