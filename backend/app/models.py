from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Project(Base):
    """Persisted exterior house renovation project across all 8 wizard steps."""

    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    current_step: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    original_image_id: Mapped[str] = mapped_column(String(64), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    original_stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    original_file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    original_width: Mapped[int] = mapped_column(Integer, nullable=False)
    original_height: Mapped[int] = mapped_column(Integer, nullable=False)

    reference_width_ft: Mapped[float] = mapped_column(Float, default=35.0, nullable=False)

    segmentation_engine: Mapped[str | None] = mapped_column(String(64), nullable=True)
    segmentation_overlay_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    building_width_px: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detected_components_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    preferences_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    renovated_image_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    generation_engine: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_ai_image_generated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ai_limitation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    architectural_plan: Mapped[str | None] = mapped_column(Text, nullable=True)
    generation_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    generation_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    design_variants_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    active_variant_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    rate_overrides_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    estimates_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    report_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )
