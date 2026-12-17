from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import UPLOAD_DIR

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
READ_CHUNK_SIZE = 1024 * 1024  # 1 MB
MAX_IMAGE_DIMENSION = 800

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


def _validate_and_downscale_image(
    data: bytes,
    max_dimension: int = MAX_IMAGE_DIMENSION,
) -> tuple[bytes, str, int, int]:
    """Validate image bytes and resize to at most max_dimension x max_dimension."""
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
            normalized = ImageOps.exif_transpose(decoded)
            width, height = normalized.size
            if width <= 0 or height <= 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Image has invalid dimensions.",
                )

            if width > max_dimension or height > max_dimension:
                if image_format == "JPEG" and normalized.mode not in ("RGB", "L"):
                    normalized = normalized.convert("RGB")
                normalized.thumbnail(
                    (max_dimension, max_dimension),
                    Image.Resampling.LANCZOS,
                )
                width, height = normalized.size
                out_buf = BytesIO()
                save_kwargs = {"quality": 88, "optimize": True} if image_format in ("JPEG", "WEBP") else {"optimize": True}
                normalized.save(out_buf, format=image_format, **save_kwargs)
                output_bytes = out_buf.getvalue()
            else:
                output_bytes = data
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

    return output_bytes, image_format, width, height


def _resolve_extension(image_format: str, original_filename: str) -> str:
    """Choose a safe file extension matching the verified image format."""
    original_ext = Path(original_filename).suffix.lower()
    if image_format == "JPEG" and original_ext in JPEG_EXTENSIONS:
        return original_ext
    return FORMAT_TO_EXTENSION[image_format]


async def save_uploaded_house_image(
    file: UploadFile,
    max_dimension: int = MAX_IMAGE_DIMENSION,
) -> dict[str, object]:
    """Validate, downscale to max_dimension, persist, and summarize an uploaded house image."""
    safe_original_name = Path(file.filename or "").name.strip()
    if not safe_original_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A valid filename is required.",
        )

    raw_data = await _read_upload_with_limit(file)
    output_bytes, image_format, width, height = _validate_and_downscale_image(
        raw_data,
        max_dimension=max_dimension,
    )

    image_id = str(uuid4())
    extension = _resolve_extension(image_format, safe_original_name)
    stored_filename = f"{image_id}{extension}"

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    destination = UPLOAD_DIR / stored_filename
    destination.write_bytes(output_bytes)

    return {
        "image_id": image_id,
        "filename": stored_filename,
        "original_filename": safe_original_name,
        "file_size": len(output_bytes),
        "dimensions": {
            "width": width,
            "height": height,
        },
        "status": "uploaded",
    }
