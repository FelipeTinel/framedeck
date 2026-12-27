"""Minimal S3/R2/MinIO storage wrapper using boto3 presigned URLs."""

import base64
from functools import lru_cache
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import Settings, get_settings


def build_object_key(sha256: str) -> str:
    return f"objects/{sha256}"


def sha256_hex_to_base64(sha256_hex: str) -> str:
    return base64.b64encode(bytes.fromhex(sha256_hex)).decode("ascii")


class StorageService:
    """Thin wrapper over S3-compatible object storage (Cloudflare R2 / MinIO)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = None

    @property
    def client(self):
        if self._client is None:
            kwargs: dict[str, Any] = {
                "service_name": "s3",
                "region_name": self._settings.s3_region,
                "config": Config(signature_version="s3v4"),
            }
            if self._settings.s3_endpoint_url:
                kwargs["endpoint_url"] = self._settings.s3_endpoint_url
            if self._settings.s3_access_key_id:
                kwargs["aws_access_key_id"] = self._settings.s3_access_key_id
            if self._settings.s3_secret_access_key:
                kwargs["aws_secret_access_key"] = self._settings.s3_secret_access_key
            self._client = boto3.client(**kwargs)
        return self._client

    def generate_presigned_put(
        self,
        key: str,
        *,
        content_length: int,
        content_type: str,
        sha256_hex: str,
        expires_in: int | None = None,
    ) -> tuple[str, dict[str, str]]:
        """Generate a presigned PUT URL enforcing ContentLength and ChecksumSHA256."""
        checksum_b64 = sha256_hex_to_base64(sha256_hex)
        ttl = expires_in or self._settings.presign_put_expire_seconds
        url = self.client.generate_presigned_url(
            ClientMethod="put_object",
            Params={
                "Bucket": self._settings.s3_bucket,
                "Key": key,
                "ContentType": content_type,
                "ContentLength": content_length,
                "ChecksumSHA256": checksum_b64,
            },
            ExpiresIn=ttl,
        )
        # Browsers forbid setting Content-Length explicitly on XHR/fetch; it is bound by signature.
        required_headers = {
            "Content-Type": content_type,
            "x-amz-checksum-sha256": checksum_b64,
        }
        return url, required_headers

    def generate_presigned_get(
        self,
        key: str,
        *,
        expires_in: int | None = None,
        download_filename: str | None = None,
    ) -> str:
        ttl = expires_in or self._settings.presign_get_expire_seconds
        params: dict[str, Any] = {
            "Bucket": self._settings.s3_bucket,
            "Key": key,
        }
        if download_filename:
            safe_name = download_filename.replace('"', "_").replace("\r", "").replace("\n", "")
            params["ResponseContentDisposition"] = f'attachment; filename="{safe_name}"'
        return self.client.generate_presigned_url(
            ClientMethod="get_object",
            Params=params,
            ExpiresIn=ttl,
        )

    def head_object(self, key: str) -> dict[str, Any] | None:
        try:
            return self.client.head_object(Bucket=self._settings.s3_bucket, Key=key)
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            status_code = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in {"404", "NoSuchKey", "NotFound"} or status_code == 404:
                return None
            raise

    def delete_object(self, key: str) -> None:
        self.client.delete_object(Bucket=self._settings.s3_bucket, Key=key)


@lru_cache
def get_storage_service() -> StorageService:
    return StorageService(get_settings())
