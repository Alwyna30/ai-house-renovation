import json
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import GENERATED_DIR, MASK_DIR, REPORT_DIR, UPLOAD_DIR
from app.database import get_db
from app.models import Project
from app.schemas import (
    ComponentKey,
    CostEstimateSummary,
    DesignVariant,
    DetectedComponent,
    EstimateRequest,
    GenerateRequest,
    ImageDimensions,
    MaskUpdateRequest,
    PreferencesPayload,
    ProjectCreateRequest,
    ProjectListItem,
    ProjectResponse,
    ProjectUpdateRequest,
    RateOverride,
)
from app.services.catalog_service import build_default_preferences, get_catalog
from app.services.estimation_service import (
    calculate_renovation_estimate,
    refresh_component_areas,
)
from app.services.generation_service import generate_renovated_visualization
from app.services.report_service import generate_project_pdf_report
from app.services.segmentation_service import (
    analyze_house_exterior,
    apply_manual_mask_edit,
)

router = APIRouter(prefix="/api/v1", tags=["projects"])


def _load_components(project: Project) -> list[DetectedComponent]:
    if not project.detected_components_json:
        return []
    return [DetectedComponent(**item) for item in json.loads(project.detected_components_json)]


def _save_components(project: Project, components: list[DetectedComponent]) -> None:
    project.detected_components_json = json.dumps([item.model_dump() for item in components])


def _load_preferences(project: Project) -> PreferencesPayload | None:
    if not project.preferences_json:
        return None
    raw = json.loads(project.preferences_json)
    # Backfill newly introduced components on older saved projects cleanly
    defaults = build_default_preferences(raw.get("style_id", "modern_minimalist"))
    merged_components = {k: v.model_dump() for k, v in defaults.components.items()}
    merged_components.update(raw.get("components") or {})
    raw["components"] = merged_components
    raw.setdefault("renovation_scope", "moderate")
    return PreferencesPayload(**raw)


def _load_variants(project: Project) -> list[DesignVariant]:
    if not project.design_variants_json:
        return []
    return [DesignVariant(**item) for item in json.loads(project.design_variants_json)]


def _save_variants(project: Project, variants: list[DesignVariant]) -> None:
    project.design_variants_json = json.dumps([item.model_dump() for item in variants])


def _load_rate_overrides(project: Project) -> dict[ComponentKey, RateOverride]:
    if not project.rate_overrides_json:
        return {}
    raw = json.loads(project.rate_overrides_json)
    return {k: RateOverride(**v) for k, v in raw.items()}


def _save_rate_overrides(project: Project, overrides: dict[ComponentKey, RateOverride]) -> None:
    project.rate_overrides_json = json.dumps({k: v.model_dump() for k, v in overrides.items()})


def _load_estimates(project: Project) -> CostEstimateSummary | None:
    if not project.estimates_json:
        return None
    return CostEstimateSummary(**json.loads(project.estimates_json))


def _get_project_or_404(db: Session, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )
    return project


def _recompute_estimates_for_project(project: Project) -> None:
    components = _load_components(project)
    if not components:
        return
    preferences = _load_preferences(project)
    rate_overrides = _load_rate_overrides(project)
    estimates = calculate_renovation_estimate(
        components=components,
        preferences=preferences,
        reference_width_ft=project.reference_width_ft,
        building_width_px=project.building_width_px,
        image_width_px=project.original_width,
        rate_overrides=rate_overrides,
    )
    project.estimates_json = json.dumps(estimates.model_dump())


def _serialize_project(project: Project) -> ProjectResponse:
    return ProjectResponse(
        id=project.id,
        name=project.name,
        current_step=project.current_step,
        original_image_id=project.original_image_id,
        original_filename=project.original_filename,
        original_file_size=project.original_file_size,
        original_dimensions=ImageDimensions(
            width=project.original_width,
            height=project.original_height,
        ),
        original_image_url=f"/storage/uploads/{project.original_stored_filename}",
        reference_width_ft=project.reference_width_ft,
        segmentation_engine=project.segmentation_engine,
        segmentation_overlay_url=(
            f"/storage/masks/{project.segmentation_overlay_filename}"
            if project.segmentation_overlay_filename
            else None
        ),
        building_width_px=project.building_width_px,
        detected_components=_load_components(project),
        preferences=_load_preferences(project),
        renovated_image_url=(
            f"/storage/generated/{project.renovated_image_filename}"
            if project.renovated_image_filename
            else None
        ),
        generation_engine=project.generation_engine,
        is_ai_image_generated=bool(project.is_ai_image_generated),
        ai_limitation_reason=project.ai_limitation_reason,
        architectural_plan=project.architectural_plan,
        generation_prompt=project.generation_prompt,
        generation_note=project.generation_note,
        design_variants=_load_variants(project),
        active_variant_id=project.active_variant_id,
        rate_overrides=_load_rate_overrides(project),
        estimates=_load_estimates(project),
        report_url=(
            f"/api/v1/projects/{project.id}/report"
            if project.report_filename
            else None
        ),
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


@router.get("/catalog")
def read_catalog() -> dict[str, object]:
    """Return scopes, architectural styles, rich material metadata, and color palettes."""
    return get_catalog()


@router.get("/projects", response_model=list[ProjectListItem])
def list_projects(db: Session = Depends(get_db)) -> list[ProjectListItem]:
    """Return saved renovation projects ordered by most recently updated."""
    projects = db.scalars(select(Project).order_by(Project.updated_at.desc())).all()
    items: list[ProjectListItem] = []
    for project in projects:
        estimates = _load_estimates(project)
        items.append(
            ProjectListItem(
                id=project.id,
                name=project.name,
                current_step=project.current_step,
                original_filename=project.original_filename,
                original_image_url=f"/storage/uploads/{project.original_stored_filename}",
                renovated_image_url=(
                    f"/storage/generated/{project.renovated_image_filename}"
                    if project.renovated_image_filename
                    else None
                ),
                grand_total_inr=estimates.grand_total_inr if estimates else None,
                created_at=project.created_at,
                updated_at=project.updated_at,
            )
        )
    return items


@router.post("/projects", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreateRequest,
    db: Session = Depends(get_db),
) -> ProjectResponse:
    """Create and persist a renovation project from a validated uploaded image."""
    safe_stored = Path(payload.filename).name
    if not (UPLOAD_DIR / safe_stored).is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Uploaded image file not found on server.",
        )

    default_name = Path(payload.original_filename).stem or "House Renovation"
    project_name = (payload.name or f"{default_name} Renovation").strip()[:200]

    project = Project(
        id=str(uuid4()),
        name=project_name,
        current_step=1,
        original_image_id=payload.image_id,
        original_filename=Path(payload.original_filename).name,
        original_stored_filename=safe_stored,
        original_file_size=payload.file_size,
        original_width=payload.dimensions.width,
        original_height=payload.dimensions.height,
        reference_width_ft=payload.reference_width_ft,
        preferences_json=json.dumps(build_default_preferences().model_dump()),
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return _serialize_project(project)


@router.get("/projects/{project_id}", response_model=ProjectResponse)
def get_project(project_id: str, db: Session = Depends(get_db)) -> ProjectResponse:
    """Retrieve a single renovation project with all step artifacts."""
    project = _get_project_or_404(db, project_id)
    return _serialize_project(project)


@router.patch("/projects/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: str,
    payload: ProjectUpdateRequest,
    db: Session = Depends(get_db),
) -> ProjectResponse:
    """Update project name, step, facade calibration, enabled components, or active variant."""
    project = _get_project_or_404(db, project_id)

    if payload.name is not None:
        project.name = payload.name.strip()
    if payload.current_step is not None:
        project.current_step = payload.current_step

    if payload.active_variant_id is not None:
        variants = _load_variants(project)
        matched = next((v for v in variants if v.variant_id == payload.active_variant_id), None)
        if not matched:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Selected design variant not found.",
            )
        project.active_variant_id = matched.variant_id
        project.renovated_image_filename = matched.image_filename
        project.generation_engine = matched.engine
        project.is_ai_image_generated = matched.is_ai_image_generated
        project.ai_limitation_reason = matched.ai_limitation_reason
        project.architectural_plan = matched.architectural_plan
        project.generation_prompt = matched.prompt
        project.generation_note = matched.note

    recalc_needed = False
    if payload.reference_width_ft is not None:
        project.reference_width_ft = payload.reference_width_ft
        recalc_needed = True

    components = _load_components(project)
    if components and payload.enabled_components is not None:
        updated_comps = []
        for comp in components:
            if comp.component in payload.enabled_components:
                comp = comp.model_copy(
                    update={"enabled": bool(payload.enabled_components[comp.component])}
                )
            updated_comps.append(comp)
        components = updated_comps
        recalc_needed = True

    if components and recalc_needed:
        components = refresh_component_areas(
            components,
            reference_width_ft=project.reference_width_ft,
            building_width_px=project.building_width_px,
            image_width_px=project.original_width,
        )
        _save_components(project, components)
        _recompute_estimates_for_project(project)

    db.commit()
    db.refresh(project)
    return _serialize_project(project)


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: str, db: Session = Depends(get_db)) -> None:
    """Delete a renovation project and clean up all associated generated files."""
    project = _get_project_or_404(db, project_id)
    components = _load_components(project)
    variants = _load_variants(project)
    stored_original = project.original_stored_filename
    overlay_file = project.segmentation_overlay_filename
    renovated_file = project.renovated_image_filename
    report_file = project.report_filename

    db.delete(project)
    db.commit()

    if overlay_file:
        (MASK_DIR / overlay_file).unlink(missing_ok=True)
    for comp in components:
        if comp.mask_filename:
            (MASK_DIR / comp.mask_filename).unlink(missing_ok=True)
    if renovated_file:
        (GENERATED_DIR / renovated_file).unlink(missing_ok=True)
    for variant in variants:
        (GENERATED_DIR / variant.image_filename).unlink(missing_ok=True)
    if report_file:
        (REPORT_DIR / report_file).unlink(missing_ok=True)

    other_ref = db.scalars(
        select(Project.id).where(Project.original_stored_filename == stored_original)
    ).first()
    if not other_ref:
        (UPLOAD_DIR / stored_original).unlink(missing_ok=True)


@router.post("/projects/{project_id}/analyze", response_model=ProjectResponse)
def analyze_project_exterior(
    project_id: str,
    db: Session = Depends(get_db),
) -> ProjectResponse:
    """Run Computer Vision architectural segmentation on the project's house photo."""
    project = _get_project_or_404(db, project_id)
    image_path = UPLOAD_DIR / project.original_stored_filename
    if not image_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Original house image is missing from storage.",
        )

    analysis = analyze_house_exterior(
        project_id=project.id,
        image_path=image_path,
        reference_width_ft=project.reference_width_ft,
    )

    project.segmentation_engine = str(analysis["segmentation_engine"])
    project.segmentation_overlay_filename = str(analysis["overlay_filename"])
    project.building_width_px = int(analysis["building_width_px"])
    components: list[DetectedComponent] = analysis["components"]
    _save_components(project, components)

    if not project.preferences_json:
        project.preferences_json = json.dumps(build_default_preferences().model_dump())

    _recompute_estimates_for_project(project)
    project.current_step = max(project.current_step, 2)

    db.commit()
    db.refresh(project)
    return _serialize_project(project)


@router.put("/projects/{project_id}/masks", response_model=ProjectResponse)
def update_component_mask(
    project_id: str,
    payload: MaskUpdateRequest,
    db: Session = Depends(get_db),
) -> ProjectResponse:
    """Apply user-drawn mask region corrections for a specific architectural component."""
    project = _get_project_or_404(db, project_id)
    image_path = UPLOAD_DIR / project.original_stored_filename
    if not image_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Original house image is missing from storage.",
        )

    components = _load_components(project)
    if not components:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Run architectural analysis before editing masks.",
        )

    updated_components, overlay_filename = apply_manual_mask_edit(
        project_id=project.id,
        image_path=image_path,
        component=payload.component,
        mask_png_base64=payload.mask_png_base64,
        existing_components=components,
        reference_width_ft=project.reference_width_ft,
        building_width_px=project.building_width_px,
        enabled=payload.enabled,
    )

    project.segmentation_overlay_filename = overlay_filename
    _save_components(project, updated_components)
    _recompute_estimates_for_project(project)

    db.commit()
    db.refresh(project)
    return _serialize_project(project)


@router.put("/projects/{project_id}/preferences", response_model=ProjectResponse)
def save_project_preferences(
    project_id: str,
    payload: PreferencesPayload,
    db: Session = Depends(get_db),
) -> ProjectResponse:
    """Save Step 3 exterior style, scope, color, material, and texture preferences."""
    project = _get_project_or_404(db, project_id)
    project.preferences_json = json.dumps(payload.model_dump())

    components = _load_components(project)
    if components:
        updated = []
        for comp in components:
            pref = payload.components.get(comp.component)
            if pref is not None:
                comp = comp.model_copy(update={"enabled": pref.enabled})
            updated.append(comp)
        _save_components(project, updated)
        _recompute_estimates_for_project(project)

    project.current_step = max(project.current_step, 3)
    db.commit()
    db.refresh(project)
    return _serialize_project(project)


@router.post("/projects/{project_id}/generate", response_model=ProjectResponse)
async def generate_project_renovation(
    project_id: str,
    payload: GenerateRequest | None = None,
    db: Session = Depends(get_db),
) -> ProjectResponse:
    """Run Step 4 AI image-to-image renovation and store the new design variant."""
    project = _get_project_or_404(db, project_id)
    image_path = UPLOAD_DIR / project.original_stored_filename
    if not image_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Original house image is missing from storage.",
        )

    components = _load_components(project)
    if not components:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Analyze the house photo before generating a renovation.",
        )

    preferences = _load_preferences(project) or build_default_preferences()
    if payload:
        updates = {}
        if payload.generation_mode is not None:
            updates["generation_mode"] = payload.generation_mode
        if payload.renovation_scope is not None:
            updates["renovation_scope"] = payload.renovation_scope
        if payload.ai_strength is not None:
            updates["ai_strength"] = payload.ai_strength
        if payload.style_id is not None and payload.style_id != preferences.style_id:
            preset = build_default_preferences(payload.style_id)
            updates["style_id"] = preset.style_id
            updates["components"] = preset.components
        if updates:
            preferences = preferences.model_copy(update=updates)
            project.preferences_json = json.dumps(preferences.model_dump())

    result = await generate_renovated_visualization(
        project_id=project.id,
        image_path=image_path,
        overlay_filename=project.segmentation_overlay_filename,
        components=components,
        preferences=preferences,
        variant_label=payload.variant_label if payload else None,
    )

    variant: DesignVariant = result["variant"]
    variants = _load_variants(project)
    variants.append(variant)
    # Keep most recent 6 variants per project to avoid unbounded disk buildup
    if len(variants) > 6:
        removed = variants[:-6]
        variants = variants[-6:]
        for old in removed:
            (GENERATED_DIR / old.image_filename).unlink(missing_ok=True)
    _save_variants(project, variants)

    project.active_variant_id = variant.variant_id
    project.renovated_image_filename = str(result["filename"])
    project.generation_engine = str(result["engine"])
    project.is_ai_image_generated = bool(result["is_ai_image_generated"])
    project.ai_limitation_reason = result["ai_limitation_reason"]
    project.architectural_plan = result["architectural_plan"]
    project.generation_prompt = str(result["prompt"])
    project.generation_note = str(result["note"])
    project.current_step = max(project.current_step, 4)

    _recompute_estimates_for_project(project)
    db.commit()
    db.refresh(project)
    return _serialize_project(project)


@router.post("/projects/{project_id}/estimate", response_model=ProjectResponse)
def estimate_project_costs(
    project_id: str,
    payload: EstimateRequest | None = None,
    db: Session = Depends(get_db),
) -> ProjectResponse:
    """Recalculate calibrated surface areas, tile/paint quantities, and editable INR costs."""
    project = _get_project_or_404(db, project_id)
    components = _load_components(project)
    if not components:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Analyze the house photo before calculating estimates.",
        )

    if payload and payload.reference_width_ft is not None:
        project.reference_width_ft = payload.reference_width_ft

    components = refresh_component_areas(
        components,
        reference_width_ft=project.reference_width_ft,
        building_width_px=project.building_width_px,
        image_width_px=project.original_width,
    )

    if payload:
        updated = []
        for comp in components:
            updates = {}
            if payload.area_overrides and comp.component in payload.area_overrides:
                override_val = max(0.0, float(payload.area_overrides[comp.component]))
                updates["manual_area_sqft"] = override_val
                updates["is_approximate"] = False
            if payload.enabled_components and comp.component in payload.enabled_components:
                updates["enabled"] = bool(payload.enabled_components[comp.component])
            updated.append(comp.model_copy(update=updates) if updates else comp)
        components = updated

        if payload.rate_overrides is not None:
            existing_rates = _load_rate_overrides(project)
            existing_rates.update(payload.rate_overrides)
            _save_rate_overrides(project, existing_rates)

    _save_components(project, components)
    _recompute_estimates_for_project(project)
    project.current_step = max(project.current_step, 6)

    db.commit()
    db.refresh(project)
    return _serialize_project(project)


@router.get("/projects/{project_id}/report")
def download_project_report(
    project_id: str,
    db: Session = Depends(get_db),
) -> FileResponse:
    """Generate and return the downloadable PDF renovation report."""
    project = _get_project_or_404(db, project_id)
    _recompute_estimates_for_project(project)

    preferences = _load_preferences(project)
    estimates = _load_estimates(project)
    report_path = generate_project_pdf_report(project, preferences, estimates)

    project.report_filename = report_path.name
    project.current_step = 8
    db.commit()

    safe_slug = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in project.name).strip("_")
    download_name = f"{safe_slug or 'house_renovation'}_report.pdf"
    return FileResponse(
        path=str(report_path),
        media_type="application/pdf",
        filename=download_name,
    )
