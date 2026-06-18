"""
Backblaze B2 object storage — S3-compatible async client.

Files are stored at:  {bucket}/{user_id}/{filename}
Access is via presigned URLs (time-limited, no auth header needed in browser).
"""
import aiobotocore.session
from botocore.config import Config

from src.core.config import settings


def _region() -> str:
    # Extract region from endpoint: s3.us-east-005.backblazeb2.com → us-east-005
    parts = settings.B2_ENDPOINT.split(".")
    return parts[1] if len(parts) >= 2 else "us-east-005"


def _make_client():
    session = aiobotocore.session.get_session()
    return session.create_client(
        "s3",
        endpoint_url=f"https://{settings.B2_ENDPOINT}",
        aws_access_key_id=settings.B2_KEY_ID,
        aws_secret_access_key=settings.B2_APPLICATION_KEY,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
        ),
        region_name=_region(),
    )


async def upload_file(user_id: str, filename: str, data: bytes, content_type: str = "application/octet-stream") -> str:
    """Upload bytes to B2. Returns the object key."""
    key = f"{user_id}/{filename}"
    async with _make_client() as client:
        await client.put_object(
            Bucket=settings.B2_BUCKET,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
    return key


async def generate_presigned_url(key: str, expires_in: int = 3600) -> str:
    """Return a time-limited URL to download the object directly from B2."""
    async with _make_client() as client:
        url = await client.generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.B2_BUCKET, "Key": key},
            ExpiresIn=expires_in,
        )
    return url


async def download_file(key: str) -> bytes:
    """Download and return raw bytes for a stored object."""
    async with _make_client() as client:
        response = await client.get_object(Bucket=settings.B2_BUCKET, Key=key)
        return await response["Body"].read()


async def delete_file(key: str) -> None:
    """Delete an object from B2."""
    async with _make_client() as client:
        await client.delete_object(Bucket=settings.B2_BUCKET, Key=key)
