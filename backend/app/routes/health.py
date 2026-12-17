from fastapi import APIRouter, Request

router = APIRouter(prefix="/api/v1", tags=["health"])


@router.get("/health")
def health_check(request: Request) -> dict[str, str]:
    """Return service health status, application name, and version."""
    return {
        "status": "ok",
        "application": request.app.title,
        "version": request.app.version,
    }
