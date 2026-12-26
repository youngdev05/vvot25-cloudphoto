"""Статические страницы фотоархива. Имя объекта и URL кодируются раздельно."""
import json
import re
from html import escape
from urllib.parse import quote

from botocore.exceptions import ClientError
from .storage import prefix

TITLE = "Фотоархив"
BACK = '<p>Вернуться на <a href="index.html">главную страницу</a> фотоархива</p>'
ERROR = '<p>Ошибка при доступе к фотоархиву. Вернитесь на <a href="index.html">главную страницу</a> фотоархива.</p>'
GALLERY = """<link rel="stylesheet" type="text/css" href="https://cdnjs.cloudflare.com/ajax/libs/galleria/1.6.1/themes/classic/galleria.classic.min.css" />
<style>.galleria{ width: 960px; height: 540px; background: #000 }</style>
<script src="https://ajax.googleapis.com/ajax/libs/jquery/3.6.0/jquery.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/galleria/1.6.1/galleria.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/galleria/1.6.1/themes/classic/galleria.classic.min.js"></script>"""
RUN = "<script>(function() { Galleria.run('.galleria'); }());</script>"


def page(title, heading, body, extra=""):
    return f"""<!doctype html>
<html>
    <head>
        <meta charset="utf-8">
        <title>{title}</title>
        {extra}
    </head>
    <body>
        <h1>{heading}</h1>
        {body}
    </body>
</html>
""".encode("utf-8")


def index(names):
    body = "<p>Фотоархив пустой.</p>"
    if names:
        items = [f'<li><a href="album{i}.html">{escape(name)}</a></li>'
                 for i, name in enumerate(names, 1)]
        body = "<ul>\n" + "\n".join(items) + "\n</ul>"
    return page(TITLE, TITLE, body)


def album(name, photos):
    title = f'Фотоальбом "{escape(name)}"'
    if not photos:
        return page(title, title, "<p>Фотоальбом пустой.</p>\n" + BACK)
    tags = []
    for filename in photos:
        url = quote(prefix(name) + filename, safe="/")
        tags.append(f'<img src="{escape(url)}" data-title="{escape(filename)}">')
    content = '<div class="galleria">\n' + "\n".join(tags) + "\n</div>\n"
    return page(title, title, content + BACK + "\n" + RUN, GALLERY)


def configure(archive):
    s3, bucket = archive.s3, archive.bucket
    try:
        policy = json.loads(s3.get_bucket_policy(Bucket=bucket)["Policy"])
    except ClientError as error:
        if error.response["Error"]["Code"] not in ("NoSuchBucketPolicy", "NoSuchPolicy", "404"):
            raise
        policy = {"Version": "2012-10-17", "Statement": []}
    statements = policy["Statement"]
    if isinstance(statements, dict):
        statements = [statements]
    sid = "CloudphotoPublicRead"
    policy["Statement"] = [s for s in statements if s.get("Sid") != sid] + [{
        "Sid": sid, "Effect": "Allow", "Principal": "*",
        "Action": "s3:GetObject", "Resource": f"arn:aws:s3:::{bucket}/*",
    }]
    s3.put_bucket_policy(Bucket=bucket, Policy=json.dumps(policy))
    s3.put_bucket_website(Bucket=bucket, WebsiteConfiguration={
        "IndexDocument": {"Suffix": "index.html"}, "ErrorDocument": {"Key": "error.html"}
    })


def publish(archive):
    configure(archive)
    names = archive.albums()
    stale = {k for k in archive.keys("album") if re.fullmatch(r"album[1-9][0-9]*\.html", k)}
    mime = "text/html; charset=utf-8"
    for i, name in enumerate(names, 1):
        key = f"album{i}.html"
        archive.put(key, album(name, archive.photos(name)), mime)
        stale.discard(key)
    archive.put("error.html", page(TITLE, "Ошибка", ERROR), mime)
    archive.put("index.html", index(names), mime)
    for key in stale:
        archive.remove(key)
