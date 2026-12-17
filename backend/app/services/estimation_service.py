import math

from app.schemas import (
    ComponentKey,
    CostEstimateSummary,
    DetectedComponent,
    EstimateItem,
    PreferencesPayload,
    RateOverride,
)
from app.services.catalog_service import build_default_preferences, get_material_spec

SCAFFOLDING_PREP_RATE = 0.05  # 5% scaffolding & surface preparation
GST_RATE = 0.18  # 18% GST
PILLAR_WRAP_MULTIPLIER = 2.5  # 2D front elevation width -> 3D column wrap factor


def compute_scale_factors(
    reference_width_ft: float,
    building_width_px: int | None,
    image_width_px: int,
) -> tuple[float, float]:
    """Return (ft_per_px, sq_ft_per_px) from reference facade width and detected span."""
    effective_px = (
        building_width_px
        if building_width_px and building_width_px > 40
        else int(image_width_px * 0.72)
    )
    effective_px = max(effective_px, 40)
    ft_per_px = reference_width_ft / float(effective_px)
    return ft_per_px, ft_per_px * ft_per_px


def refresh_component_areas(
    components: list[DetectedComponent],
    reference_width_ft: float,
    building_width_px: int | None,
    image_width_px: int,
) -> list[DetectedComponent]:
    """Update estimated_area_sqft and linear_length_ft for each detected component."""
    ft_per_px, sq_ft_per_px = compute_scale_factors(
        reference_width_ft=reference_width_ft,
        building_width_px=building_width_px,
        image_width_px=image_width_px,
    )
    updated: list[DetectedComponent] = []
    for comp in components:
        multiplier = PILLAR_WRAP_MULTIPLIER if comp.component == "pillars" else 1.0
        area_sqft = (
            round(comp.pixel_count * sq_ft_per_px * multiplier, 1)
            if comp.pixel_count > 0
            else 0.0
        )
        linear_ft: float | None = None
        if comp.bbox and comp.component in {"railings", "parapets", "gates", "balconies"}:
            linear_ft = round(comp.bbox[2] * ft_per_px, 1)

        updated.append(
            comp.model_copy(
                update={
                    "estimated_area_sqft": area_sqft,
                    "linear_length_ft": linear_ft,
                    "is_approximate": comp.manual_area_sqft is None,
                }
            )
        )
    return updated


def calculate_renovation_estimate(
    components: list[DetectedComponent],
    preferences: PreferencesPayload | None,
    reference_width_ft: float,
    building_width_px: int | None,
    image_width_px: int,
    rate_overrides: dict[ComponentKey, RateOverride] | None = None,
) -> CostEstimateSummary:
    """Calculate calibrated surface areas, tile/paint quantities, and editable INR costs."""
    prefs = preferences or build_default_preferences()
    default_prefs = build_default_preferences()
    _, sq_ft_per_px = compute_scale_factors(
        reference_width_ft=reference_width_ft,
        building_width_px=building_width_px,
        image_width_px=image_width_px,
    )

    items: list[EstimateItem] = []
    total_area = 0.0
    material_subtotal = 0.0
    labor_subtotal = 0.0

    for comp in components:
        comp_key: ComponentKey = comp.component
        pref = prefs.components.get(comp_key)
        if not comp.enabled or (pref and not pref.enabled):
            continue

        multiplier = PILLAR_WRAP_MULTIPLIER if comp_key == "pillars" else 1.0
        is_approx = comp.manual_area_sqft is None
        area_sqft = (
            float(comp.manual_area_sqft)
            if comp.manual_area_sqft is not None and comp.manual_area_sqft >= 0
            else round(comp.pixel_count * sq_ft_per_px * multiplier, 1)
        )
        if area_sqft <= 0:
            continue

        material_id = (
            pref.material_id
            if pref
            else default_prefs.components[comp_key].material_id
        )
        color_hex = (
            pref.color_hex
            if pref
            else default_prefs.components[comp_key].color_hex
        )
        finish = pref.finish if pref else "matte"

        spec = get_material_spec(comp_key, material_id)
        wastage_pct = float(spec["wastage_pct"])
        sqft_per_unit = float(spec["sqft_per_unit"])
        effective_area = area_sqft * (1.0 + wastage_pct / 100.0)
        raw_qty = effective_area / sqft_per_unit
        quantity = (
            float(math.ceil(raw_qty))
            if str(spec["unit"]) == "Liters"
            else round(raw_qty, 1)
        )

        tile_count: int | None = None
        tile_size_label: str | None = None
        if spec.get("tile_size_sqft"):
            tile_count = math.ceil(effective_area / float(spec["tile_size_sqft"]))
            tile_size_label = str(spec.get("tile_size_label") or "")

        override = rate_overrides.get(comp_key) if rate_overrides else None
        mat_rate = (
            float(override.material_rate_inr)
            if override and override.material_rate_inr is not None
            else float(spec["material_rate_inr"])
        )
        lab_rate = (
            float(override.labor_rate_inr)
            if override and override.labor_rate_inr is not None
            else float(spec["labor_rate_inr"])
        )

        mat_cost = round(effective_area * mat_rate, 2)
        lab_cost = round(area_sqft * lab_rate, 2)
        comp_total = round(mat_cost + lab_cost, 2)

        if not is_approx:
            note = "User-adjusted area measurement"
        elif comp_key == "pillars":
            note = f"Approx. 2D face × {PILLAR_WRAP_MULTIPLIER}x column wrap"
        elif comp.linear_length_ft and comp_key in {"railings", "parapets", "gates"}:
            note = f"Approx. ~{comp.linear_length_ft:.1f} running ft span"
        else:
            note = "Approx. 2D elevation projection"

        total_area += area_sqft
        material_subtotal += mat_cost
        labor_subtotal += lab_cost

        items.append(
            EstimateItem(
                component=comp_key,
                label=comp.label,
                material_id=str(spec["id"]),
                material_name=str(spec["name"]),
                category=str(spec["category"]),
                color_hex=color_hex,
                finish=finish,
                area_sqft=round(area_sqft, 1),
                is_approximate=is_approx,
                measurement_note=note,
                linear_length_ft=comp.linear_length_ft,
                wastage_pct=wastage_pct,
                quantity=quantity,
                unit=str(spec["unit"]),
                tile_count=tile_count,
                tile_size_label=tile_size_label,
                material_rate_inr=mat_rate,
                labor_rate_inr=lab_rate,
                material_cost_inr=mat_cost,
                labor_cost_inr=lab_cost,
                total_cost_inr=comp_total,
            )
        )

    direct_subtotal = material_subtotal + labor_subtotal
    scaffolding_prep = round(direct_subtotal * SCAFFOLDING_PREP_RATE, 2)
    gst_amount = round((direct_subtotal + scaffolding_prep) * GST_RATE, 2)
    grand_total = round(direct_subtotal + scaffolding_prep + gst_amount, 2)

    return CostEstimateSummary(
        currency="INR",
        currency_symbol="₹",
        reference_width_ft=round(reference_width_ft, 1),
        sq_ft_per_pixel=round(sq_ft_per_px, 6),
        items=items,
        total_area_sqft=round(total_area, 1),
        material_subtotal_inr=round(material_subtotal, 2),
        labor_subtotal_inr=round(labor_subtotal, 2),
        scaffolding_prep_inr=scaffolding_prep,
        gst_inr=gst_amount,
        grand_total_inr=grand_total,
    )
