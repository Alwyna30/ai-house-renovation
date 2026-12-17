from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ComponentKey = Literal[
    "walls",
    "roof",
    "parapets",
    "windows",
    "grills",
    "doors",
    "pillars",
    "balconies",
    "railings",
    "gates",
]

RenovationScope = Literal["light", "moderate", "extensive"]


class ImageDimensions(BaseModel):
    width: int
    height: int


class DetectedComponent(BaseModel):
    component: ComponentKey
    label: str
    detected: bool
    enabled: bool = True
    pixel_count: int = 0
    area_percentage: float = 0.0
    estimated_area_sqft: float = 0.0
    manual_area_sqft: float | None = None
    linear_length_ft: float | None = None
    is_approximate: bool = True
    manually_edited: bool = False
    instance_count: int = 0
    confidence: float = 0.0
    bbox: list[int] | None = None
    color_rgb: list[int]
    mask_filename: str | None = None
    mask_url: str | None = None


class ComponentPreference(BaseModel):
    material_id: str
    color_hex: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    finish: str = "matte"
    enabled: bool = True


class PreferencesPayload(BaseModel):
    style_id: str
    renovation_scope: RenovationScope = "moderate"
    generation_mode: Literal["auto", "gemini", "local"] = "auto"
    ai_strength: float = Field(default=0.70, ge=0.2, le=0.95)
    notes: str = ""
    components: dict[ComponentKey, ComponentPreference]


class DesignVariant(BaseModel):
    variant_id: str
    label: str
    style_id: str
    renovation_scope: RenovationScope
    image_filename: str
    image_url: str
    engine: str
    is_ai_image_generated: bool = False
    ai_limitation_reason: str | None = None
    architectural_plan: str | None = None
    prompt: str
    note: str
    created_at: str


class RateOverride(BaseModel):
    material_rate_inr: float | None = Field(default=None, ge=0.0)
    labor_rate_inr: float | None = Field(default=None, ge=0.0)


class EstimateItem(BaseModel):
    component: ComponentKey
    label: str
    material_id: str
    material_name: str
    category: str
    color_hex: str
    finish: str
    area_sqft: float
    is_approximate: bool = True
    measurement_note: str = ""
    linear_length_ft: float | None = None
    wastage_pct: float
    quantity: float
    unit: str
    tile_count: int | None = None
    tile_size_label: str | None = None
    material_rate_inr: float
    labor_rate_inr: float
    material_cost_inr: float
    labor_cost_inr: float
    total_cost_inr: float


class CostEstimateSummary(BaseModel):
    currency: str = "INR"
    currency_symbol: str = "₹"
    reference_width_ft: float
    sq_ft_per_pixel: float
    items: list[EstimateItem]
    total_area_sqft: float
    material_subtotal_inr: float
    labor_subtotal_inr: float
    scaffolding_prep_inr: float
    gst_inr: float
    grand_total_inr: float


class ProjectCreateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    image_id: str
    filename: str
    original_filename: str
    file_size: int = Field(gt=0)
    dimensions: ImageDimensions
    reference_width_ft: float = Field(default=35.0, ge=10.0, le=200.0)


class ProjectUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    current_step: int | None = Field(default=None, ge=1, le=8)
    reference_width_ft: float | None = Field(default=None, ge=10.0, le=200.0)
    enabled_components: dict[ComponentKey, bool] | None = None
    active_variant_id: str | None = None


class MaskUpdateRequest(BaseModel):
    component: ComponentKey
    mask_png_base64: str
    enabled: bool = True


class GenerateRequest(BaseModel):
    generation_mode: Literal["auto", "gemini", "local"] | None = None
    renovation_scope: RenovationScope | None = None
    ai_strength: float | None = Field(default=None, ge=0.2, le=0.95)
    variant_label: str | None = None
    style_id: str | None = None


class EstimateRequest(BaseModel):
    reference_width_ft: float | None = Field(default=None, ge=10.0, le=200.0)
    area_overrides: dict[ComponentKey, float] | None = None
    enabled_components: dict[ComponentKey, bool] | None = None
    rate_overrides: dict[ComponentKey, RateOverride] | None = None


class ProjectListItem(BaseModel):
    id: str
    name: str
    current_step: int
    original_filename: str
    original_image_url: str
    renovated_image_url: str | None = None
    grand_total_inr: float | None = None
    created_at: datetime
    updated_at: datetime


class ProjectResponse(BaseModel):
    id: str
    name: str
    current_step: int
    original_image_id: str
    original_filename: str
    original_file_size: int
    original_dimensions: ImageDimensions
    original_image_url: str
    reference_width_ft: float
    segmentation_engine: str | None = None
    segmentation_overlay_url: str | None = None
    building_width_px: int | None = None
    detected_components: list[DetectedComponent] = []
    preferences: PreferencesPayload | None = None
    renovated_image_url: str | None = None
    generation_engine: str | None = None
    is_ai_image_generated: bool = False
    ai_limitation_reason: str | None = None
    architectural_plan: str | None = None
    generation_prompt: str | None = None
    generation_note: str | None = None
    design_variants: list[DesignVariant] = []
    active_variant_id: str | None = None
    rate_overrides: dict[ComponentKey, RateOverride] = {}
    estimates: CostEstimateSummary | None = None
    report_url: str | None = None
    created_at: datetime
    updated_at: datetime
