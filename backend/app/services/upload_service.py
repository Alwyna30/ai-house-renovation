from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status
from PIL import Image, UnidentifiedImageError

from app.config import UPLOAD_DIR

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
READ_CHUNK_SIZE = 1024 * 1024  # 1 MB

FORMAT_TO_EXTENSION = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
}
JPEG_EXTENSIONS = {".jpg", ".jpeg"}


async def _read_upload_with_limit(file: UploadFile) -> bytes:
    """Read uploaded bytes in chunks and reject files exceeding MAX_FILE_SIZE_BYTES."""
    chunks: list[bytes] = []
    total_size = 0

    while True:
        chunk = await file.read(READ_CHUNK_SIZE)
        if not chunk:
            break
        total_size += len(chunk)
        if total_size > MAX_FILE_SIZE_BYTES:
            raise HTTPException(
                status_code=413,
                detail="File size exceeds the 10 MB maximum limit.",
            )
        chunks.append(chunk)

    if total_size == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    return b"".join(chunks)


def _validate_image_bytes(data: bytes) -> tuple[str, int, int]:
    """Validate actual image content using Pillow and return (format, width, height)."""
    try:
        with Image.open(BytesIO(data)) as img:
            image_format = (img.format or "").upper()
            if image_format not in FORMAT_TO_EXTENSION:
                raise HTTPException(
                    status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                    detail="Unsupported image format. Allowed formats: JPG, JPEG, PNG, WEBP.",
                )
            img.verify()

        with Image.open(BytesIO(data)) as decoded:
            decoded.load()
            width, height = decoded.size
    except HTTPException:
        raise
    except Image.DecompressionBombError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Image dimensions exceed safe processing limits.",
        ) from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or corrupted image file.",
        ) from exc

    if width <= 0 or height <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Image has invalid dimensions.",
        )

    return image_format, width, height


def _resolve_extension(image_format: str, original_filename: str) -> str:
    """Choose a safe file extension matching the verified image format."""
    original_ext = Path(original_filename).suffix.lower()
    if image_format == "JPEG" and original_ext in JPEG_EXTENSIONS:
        return original_ext
    return FORMAT_TO_EXTENSION[image_format]


async def save_uploaded_house_image(file: UploadFile) -> dict[str, object]:
    """Validate, persist, and summarize an uploaded house exterior image."""
    safe_original_name = Path(file.filename or "").name.strip()
    if not safe_original_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A valid filename is required.",
        )

    data = await _read_upload_with_limit(file)
    image_format, width, height = _validate_image_bytes(data)

    image_id = str(uuid4())
    extension = _resolve_extension(image_format, safe_original_name)
    stored_filename = f"{image_id}{extension}"

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    destination = UPLOAD_DIR / stored_filename
    destination.write_bytes(data)

    return {
        "image_id": image_id,
        "filename": stored_filename,
        "original_filename": safe_original_name,
        "file_size": len(data),
        "dimensions": {
            "width": width,
            "height": height,
        },
        "status": "uploaded",
    }
