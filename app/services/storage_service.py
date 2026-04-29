import io
from uuid import uuid4

import boto3
from botocore.client import Config

from app.core.config import get_settings


class MinioStorage:
    def __init__(self) -> None:
        settings = get_settings()
        self.bucket = settings.minio_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=("https://" if settings.minio_secure else "http://") + settings.minio_endpoint,
            aws_access_key_id=settings.minio_access_key,
            aws_secret_access_key=settings.minio_secret_key,
            config=Config(signature_version="s3v4"),
        )
        self._ensure_bucket()

    def _ensure_bucket(self) -> None:
        buckets = self.client.list_buckets().get("Buckets", [])
        names = {b["Name"] for b in buckets}
        if self.bucket not in names:
            self.client.create_bucket(Bucket=self.bucket)

    def put_bytes(self, content: bytes, filename: str, content_type: str) -> str:
        key = f"docs/{uuid4()}-{filename}"
        self.client.upload_fileobj(
            io.BytesIO(content),
            self.bucket,
            key,
            ExtraArgs={"ContentType": content_type},
        )
        return key

    def get_bytes(self, key: str) -> bytes:
        output = io.BytesIO()
        self.client.download_fileobj(self.bucket, key, output)
        return output.getvalue()
