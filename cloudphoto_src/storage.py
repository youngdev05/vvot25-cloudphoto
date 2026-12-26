import base64
import binascii
import os
import shutil
import tempfile
from contextlib import closing
from pathlib import Path


class Failure(Exception):
    pass


def jpeg(name):
    return name.lower().endswith((".jpg", ".jpeg"))


def encode(name):
    return base64.urlsafe_b64encode(name.encode("utf-8")).decode("ascii").rstrip("=")


def prefix(album):
    return f"albums/{encode(album)}/"


def decode(value):
    try:
        name = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)).decode("utf-8")
    except (ValueError, binascii.Error):
        return None
    if name and "/" not in name and encode(name) == value:
        return name


def ordered(items):
    return sorted(items, key=lambda x: x.encode("utf-8"))


class Archive:
    def __init__(self, client, bucket):
        self.s3 = client
        self.bucket = bucket

    def keys(self, start):
        pages = self.s3.get_paginator("list_objects_v2")
        for page in pages.paginate(Bucket=self.bucket, Prefix=start):
            for item in page.get("Contents", []):
                yield item["Key"]

    def albums(self):
        names = set()
        for key in self.keys("albums/"):
            _, token, rest = key.split("/", 2) if key.count("/") >= 2 else ("", "", "")
            if rest == ".album":
                name = decode(token)
                if name:
                    names.add(name)
        return ordered(names)

    def photos(self, album):
        start = prefix(album)
        keys = set(self.keys(start))
        if start + ".album" not in keys:
            raise Failure(f"В фотоархиве нет альбома с именем {album}")
        names = (k[len(start):] for k in keys)
        return ordered(n for n in names if "/" not in n and jpeg(n))

    def put(self, key, body, mime, public=False):
        opts = {"ACL": "public-read"} if public else {}
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=body, ContentType=mime, **opts)

    def upload(self, album, directory):
        root = Path(directory)
        files = {f.name: f for f in root.iterdir() if jpeg(f.name) and f.is_file()}
        if not files:
            raise Failure("В каталоге нет фотографий")
        start = prefix(album)
        self.put(start + ".album", b"", "application/octet-stream")
        for name in ordered(files):
            with files[name].open("rb") as stream:
                self.put(start + name, stream, "image/jpeg")

    def download(self, album, directory):
        root = Path(directory)
        if not root.is_dir() or not os.access(root, os.W_OK | os.X_OK):
            raise Failure("Каталог недоступен для записи")
        for name in self.photos(album):
            obj = self.s3.get_object(Bucket=self.bucket, Key=prefix(album) + name)
            with closing(obj["Body"]) as source:
                with tempfile.NamedTemporaryFile(dir=root, delete=False) as target:
                    tmp = Path(target.name)
                    try:
                        shutil.copyfileobj(source, target)
                        target.close()
                        os.replace(tmp, root / name)
                    finally:
                        tmp.unlink(missing_ok=True)

    def remove(self, key):
        self.s3.delete_object(Bucket=self.bucket, Key=key)

    def delete(self, album, photo=None):
        names = self.photos(album)
        start = prefix(album)
        if photo is not None:
            if photo not in names:
                raise Failure(f"В альбоме нет фотографии с именем {photo}")
            self.remove(start + photo)
            return
        for name in names:
            self.remove(start + name)
        self.remove(start + ".album")
