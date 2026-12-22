import hashlib
from pathlib import Path
import boto3
from app.core.config import get_settings


class StorageService:
    """Persistent private object storage (S3-compatible in production, local dir in dev)."""

    def __init__(self) -> None:
        self.settings = get_settings()

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> tuple[str, str]:
        sha256 = hashlib.sha256(data).hexdigest()
        if self.settings.STORAGE_BACKEND == "s3" and self.settings.S3_BUCKET_NAME:
            client = boto3.client(
                "s3",
                endpoint_url=self.settings.S3_ENDPOINT_URL or None,
                aws_access_key_id=self.settings.S3_ACCESS_KEY_ID,
                aws_secret_access_key=self.settings.S3_SECRET_ACCESS_KEY,
                region_name=self.settings.S3_REGION,
            )
            client.put_object(
                Bucket=self.settings.S3_BUCKET_NAME,
                Key=key,
                Body=data,
                ContentType=content_type,
            )
        else:
            dest = Path(self.settings.LOCAL_STORAGE_DIR) / key
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        return key, sha256

    def get_bytes(self, key: str) -> bytes:
        if self.settings.STORAGE_BACKEND == "s3" and self.settings.S3_BUCKET_NAME:
            client = boto3.client(
                "s3",
                endpoint_url=self.settings.S3_ENDPOINT_URL or None,
                aws_access_key_id=self.settings.S3_ACCESS_KEY_ID,
                aws_secret_access_key=self.settings.S3_SECRET_ACCESS_KEY,
                region_name=self.settings.S3_REGION,
            )
            resp = client.get_object(Bucket=self.settings.S3_BUCKET_NAME, Key=key)
            return resp["Body"].read()
        src = Path(self.settings.LOCAL_STORAGE_DIR) / key
        return src.read_bytes()
