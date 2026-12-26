import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch

from botocore.exceptions import ClientError
from cloudphoto_src import cli, site
from cloudphoto_src.storage import Archive, prefix


class Memory:
    def __init__(self):
        self.items = {}
        self.policy = None

    def get_paginator(self, operation):
        assert operation == "list_objects_v2"
        return self

    def paginate(self, Bucket, Prefix):
        for k in sorted(self.items, reverse=True):
            if k.startswith(Prefix):
                yield {"Contents": [{"Key": k}]}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.items[Key] = Body if isinstance(Body, bytes) else Body.read()

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.items[Key])}

    def delete_object(self, Bucket, Key):
        del self.items[Key]

    def get_bucket_policy(self, Bucket):
        if not self.policy:
            raise ClientError({"Error": {"Code": "NoSuchBucketPolicy"}}, "GetBucketPolicy")
        return {"Policy": self.policy}

    def put_bucket_policy(self, Bucket, Policy):
        self.policy = Policy

    def put_bucket_website(self, Bucket, WebsiteConfiguration):
        self.website = WebsiteConfiguration


class TestArchive(unittest.TestCase):
    def setUp(self):
        self.store = Memory()
        self.archive = Archive(self.store, "test")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, {k: "test" for k in cli.REQUIRED})
        env.start()
        self.addCleanup(env.stop)
        client = patch.object(cli, "client", return_value=self.store)
        client.start()
        self.addCleanup(client.stop)

    def call(self, *args, status=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(list(args))
        self.assertEqual(code, status, err.getvalue())
        self.assertEqual((out if status else err).getvalue(), "")
        return (err if status else out).getvalue()

    def test_environment_first(self):
        for key in cli.REQUIRED:
            with patch.dict(os.environ, {key: ""}):
                self.assertEqual(self.call("bad", status=1), "Не заданы переменные окружения\n")

    def test_arguments(self):
        for command in ["", "list --foo a", "upload", "delete --photo z", "download --album",
                        "mksite z", "list --album A --album B", "upload --album a/b"]:
            self.assertEqual(self.call(*command.split(), status=1), "Ошибка в аргументах\n")

    def test_empty(self):
        self.assertEqual(self.call("list"), "")
        self.call("mksite")
        self.assertIn("Фотоархив пустой.", self.store.items["index.html"].decode())
        self.assertIn("Ошибка при доступе", self.store.items["error.html"].decode())
        self.assertEqual(self.store.website["IndexDocument"]["Suffix"], "index.html")
        self.assertIn("s3:GetObject", self.store.policy)

    def test_scan_sort_and_paging(self):
        for name in ["Я", "апрель", "Январь", "Z", "a", "A", "A.", ".."]:
            self.store.items[prefix(name) + ".album"] = b""
        self.store.items["index.html"] = b""
        self.assertEqual(self.call("list"), "..\nA\nA.\nZ\na\nЯ\nЯнварь\nапрель\n")

    def test_upload_and_replace(self):
        for name in ["A.Jpg", "б.JPEG", "abc.jpg.tmp", "jpeg", "file.png"]:
            (self.root / name).write_bytes(b"one")
        (self.root / "folder.jpg").mkdir()
        (self.root / "folder.jpg" / "inside.jpg").write_bytes(b"nested")
        self.call("upload", "--path", str(self.root), "--album", "Лето")
        self.assertEqual(self.call("list", "--album", "Лето"), "A.Jpg\nб.JPEG\n")
        (self.root / "A.Jpg").write_bytes(b"two")
        self.archive.upload("Лето", self.root)
        (self.root / "A.Jpg").write_bytes(b"wrong")
        self.call("download", "--album", "Лето", "--path", str(self.root))
        self.assertEqual((self.root / "A.Jpg").read_bytes(), b"two")

    def test_independent_and_empty(self):
        file = self.root / "same.jpg"
        for name in ("A", "a"):
            file.write_bytes(name.encode())
            self.archive.upload(name, self.root)
        self.call("delete", "--album", "A", "--photo", "SAME.jpg", status=1)
        self.call("delete", "--album", "A", "--photo", "same.jpg")
        self.assertEqual(self.call("list", "--album", "A"), "")
        self.assertEqual(self.call("list"), "A\na\n")
        self.assertEqual(self.store.items[prefix("a")+"same.jpg"], b"a")
        self.call("mksite")
        self.assertIn("Фотоальбом пустой.", self.store.items["album1.html"].decode())
        self.call("delete", "--album", "A")
        self.call("mksite")
        self.assertNotIn("album2.html", self.store.items)
        self.call("delete", "--album", "a")
        self.assertEqual(self.call("list"), "")

    def test_bad_paths_and_missing(self):
        self.call("upload", "--album", "A", "--path", str(self.root), status=1)
        self.call("download", "--album", "A", "--path", str(self.root / "no"), status=1)
        for cmd in ("list", "download", "delete"):
            args = ["--path", str(self.root)] if cmd == "download" else []
            self.assertIn("В фотоархиве нет альбома с именем A",
                          self.call(cmd, "--album", "A", *args, status=1))

    def test_escaping(self):
        name = 'А & <Б> "X"'
        filename = 'фото & #1%.JPEG'
        self.store.items[prefix(name)+".album"] = b""
        self.store.items[prefix(name)+filename] = b"bytes"
        self.call("mksite")
        self.call("mksite")
        self.assertIn("&lt;Б&gt; &quot;X&quot;", self.store.items["index.html"].decode())
        body = self.store.items["album1.html"].decode()
        self.assertIn('data-title="фото &amp; #1%.JPEG"', body)
        self.assertIn("%20%26%20%231%25.JPEG", body)
        self.assertEqual(self.store.policy.count("CloudphotoPublicRead"), 1)

    def test_error_on_remote_failure(self):
        (self.root / "a.jpg").write_bytes(b"a")
        with patch.object(self.store, "put_object", side_effect=OSError("test")):
            self.call("upload", "--album", "A", "--path", str(self.root), status=1)


if __name__ == "__main__":
    unittest.main()
