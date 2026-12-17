from fastapi import APIRouter, File, UploadFile, status
from pydantic import BaseModel

from app.services.upload_service import save_uploaded_house_image

router = APIRouter(prefix="/api/v1", tags=["upload"])


class ImageDimensions(BaseModel):
    width: int
    height: int


class UploadResponse(BaseModel):
    image_id: str
    filename: str
    original_filename: str
    file_size: int
    dimensions: ImageDimensions
    status: str


MAX_UPLOAD_DIMENSION = 800


@router.post(
    "/upload",
    response_model=UploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_house_image(file: UploadFile = File(...)) -> UploadResponse:
    """Validate, downscale to max 800x800, and store an uploaded house exterior photograph."""
    try:
        result = await save_uploaded_house_image(file, max_dimension=MAX_UPLOAD_DIMENSION)
        return UploadResponse(**result)
    finally:
        await file.close()
