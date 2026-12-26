import os
import sys

from .storage import Archive, Failure

REQUIRED = ("BUCKET", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")
OPTIONS = {
    "list": {"album"},
    "upload": {"album", "path"},
    "download": {"album", "path"},
    "delete": {"album", "photo"},
    "mksite": set(),
}


def parse(argv):
    error = Failure("Ошибка в аргументах")
    if not argv or argv[0] not in OPTIONS or len(argv) % 2 == 0:
        raise error
    command = argv[0]
    params = {}
    for flag, value in zip(argv[1::2], argv[2::2]):
        key = flag[2:]
        if not flag.startswith("--") or key not in OPTIONS[command] or key in params or not value:
            raise error
        if key != "path" and "/" in value:
            raise error
        params[key] = value
    if command in ("upload", "download", "delete") and "album" not in params:
        raise error
    return command, params


def client(access, secret):
    import boto3
    from botocore.config import Config
    return boto3.client(
        "s3", endpoint_url="https://storage.yandexcloud.net", region_name="ru-central1",
        aws_access_key_id=access, aws_secret_access_key=secret,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                      request_checksum_calculation="when_required",
                      response_checksum_validation="when_required",
                      retries={"max_attempts": 3, "mode": "standard"},
                      connect_timeout=8, read_timeout=60),
    )


def main(argv=None):
    try:
        values = [os.environ.get(k) for k in REQUIRED]
        if not all(values):
            raise Failure("Не заданы переменные окружения")
        command, args = parse(sys.argv[1:] if argv is None else argv)
        bucket, access, secret = values
        archive = Archive(client(access, secret), bucket)
        album = args.get("album")
        if command == "list":
            for name in archive.photos(album) if album else archive.albums():
                print(name)
        elif command == "upload":
            archive.upload(album, args.get("path", "."))
        elif command == "download":
            archive.download(album, args.get("path", "."))
        elif command == "delete":
            archive.delete(album, args.get("photo"))
        else:
            from .site import publish
            publish(archive)
        return 0
    except Failure as exc:
        print(exc, file=sys.stderr)
    except OSError as exc:
        print(f"Ошибка ввода-вывода: {exc}", file=sys.stderr)
    except Exception as exc:
        code = getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)
        print(f"Ошибка Object Storage: {code}", file=sys.stderr)
    return 1
