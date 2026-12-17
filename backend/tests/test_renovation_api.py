import base64
import io
import math
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.config import GENERATED_DIR, MASK_DIR, REPORT_DIR, UPLOAD_DIR
from app.database import init_db
from app.main import app


def _make_complex_two_story_house_png(width: int = 560, height: int = 420) -> bytes:
    """Synthesize a complex two-story elevation with parapet, balcony, railing, pillars, grills, gate, and tree occlusion."""
    img = Image.new("RGB", (width, height), (135, 190, 240))  # Sky
    draw = ImageDraw.Draw(img)

    # Ground / driveway
    draw.rectangle([0, 345, width, height], fill=(110, 115, 120))
    # Main two-story structure
    draw.rectangle([90, 75, 470, 345], fill=(230, 224, 212))
    # Flat parapet coping band
    draw.rectangle([85, 65, 475, 90], fill=(185, 180, 172))
    # Upper balcony alcove + horizontal railing
    draw.rectangle([165, 130, 395, 200], fill=(80, 88, 98))
    draw.rectangle([165, 175, 395, 205], fill=(160, 170, 180), outline=(45, 55, 65), width=2)
    for rx in range(175, 395, 14):
        draw.line([(rx, 175), (rx, 205)], fill=(40, 45, 55), width=2)

    # Windows with security grill bars
    for wx1, wx2 in ((115, 155), (405, 445), (115, 160), (395, 445)):
        wy1 = 125 if wx1 in (115, 405) and wx2 in (155, 445) else 235
        wy2 = wy1 + 52
        draw.rectangle([wx1, wy1, wx2, wy2], fill=(42, 62, 85), outline=(255, 255, 255), width=2)
        for gy in range(wy1 + 10, wy2, 10):
            draw.line([(wx1 + 3, gy), (wx2 - 3, gy)], fill=(25, 30, 35), width=1)

    # Ground entrance door + twin pillars
    draw.rectangle([250, 245, 310, 345], fill=(92, 52, 28), outline=(240, 235, 225), width=2)
    draw.rectangle([222, 225, 238, 345], fill=(205, 198, 186))
    draw.rectangle([322, 225, 338, 345], fill=(205, 198, 186))

    # Compound wall + metallic entrance gate on right bottom
    draw.rectangle([360, 305, 495, 355], fill=(60, 68, 78))
    for gx in range(368, 492, 12):
        draw.line([(gx, 307), (gx, 353)], fill=(20, 24, 30), width=2)

    # Partial foreground tree occlusion on left edge
    draw.ellipse([25, 180, 125, 310], fill=(48, 115, 52))
    draw.rectangle([65, 295, 82, 355], fill=(90, 65, 45))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_pitched_bungalow_jpg(width: int = 480, height: int = 360) -> bytes:
    """Synthesize a single-story pitched-roof bungalow JPEG."""
    img = Image.new("RGB", (width, height), (140, 185, 235))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 295, width, height], fill=(85, 130, 75))
    draw.rectangle([90, 125, 390, 295], fill=(225, 218, 205))
    draw.polygon([(70, 130), (240, 45), (410, 130)], fill=(155, 65, 45))
    draw.rectangle([125, 155, 180, 205], fill=(45, 65, 90), outline=(255, 255, 255), width=3)
    draw.rectangle([300, 155, 355, 205], fill=(45, 65, 90), outline=(255, 255, 255), width=3)
    draw.rectangle([215, 210, 265, 295], fill=(95, 55, 30), outline=(240, 235, 225), width=2)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


@pytest.fixture()
def client():
    init_db()
    with TestClient(app) as test_client:
        yield test_client


def test_health_and_rich_catalog(client: TestClient):
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    catalog = client.get("/api/v1/catalog")
    assert catalog.status_code == 200
    data = catalog.json()
    assert data["currency"] == "INR"
    assert data["currency_symbol"] == "₹"
    assert [s["id"] for s in data["scopes"]] == ["light", "moderate", "extensive"]
    assert len(data["styles"]) == 5

    expected_components = (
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
    )
    for comp in expected_components:
        assert comp in data["materials"]
        assert comp in data["colors"]
        first_mat = data["materials"][comp][0]
        for field in ("category", "suitable_areas", "coverage_description", "durability", "maintenance"):
            assert field in first_mat and first_mat[field]


def test_upload_validation(client: TestClient):
    bad_txt = client.post(
        "/api/v1/upload",
        files={"file": ("spoof.jpg", b"plain text content", "image/jpeg")},
    )
    assert bad_txt.status_code == 400

    empty_file = client.post(
        "/api/v1/upload",
        files={"file": ("empty.png", b"", "image/png")},
    )
    assert empty_file.status_code == 400

    gif_buf = io.BytesIO()
    Image.new("RGB", (64, 64), (10, 20, 30)).save(gif_buf, format="GIF")
    bad_gif = client.post(
        "/api/v1/upload",
        files={"file": ("anim.png", gif_buf.getvalue(), "image/png")},
    )
    assert bad_gif.status_code == 415

    oversized = client.post(
        "/api/v1/upload",
        files={"file": ("huge.jpg", b"x" * (10 * 1024 * 1024 + 1), "image/jpeg")},
    )
    assert oversized.status_code == 413

    # High-res valid image (> 800px) must be downscaled to <= 800x800 on upload
    large_buf = io.BytesIO()
    Image.new("RGB", (1600, 1200), (200, 200, 200)).save(large_buf, format="JPEG")
    scaled_resp = client.post(
        "/api/v1/upload",
        files={"file": ("large_house.jpg", large_buf.getvalue(), "image/jpeg")},
    )
    assert scaled_resp.status_code == 201
    scaled = scaled_resp.json()
    try:
        assert scaled["dimensions"] == {"width": 800, "height": 600}
    finally:
        (UPLOAD_DIR / scaled["filename"]).unlink(missing_ok=True)


def test_complex_house_full_workflow_masks_variants_rates_and_pdf(client: TestClient):
    house_bytes = _make_complex_two_story_house_png()
    upload_resp = client.post(
        "/api/v1/upload",
        files={"file": ("complex_house.png", house_bytes, "image/png")},
    )
    assert upload_resp.status_code == 201
    uploaded = upload_resp.json()

    project_id = None
    try:
        create_resp = client.post(
            "/api/v1/projects",
            json={
                "name": "Complex Two-Story Villa",
                "image_id": uploaded["image_id"],
                "filename": uploaded["filename"],
                "original_filename": uploaded["original_filename"],
                "file_size": uploaded["file_size"],
                "dimensions": uploaded["dimensions"],
                "reference_width_ft": 40.0,
            },
        )
        assert create_resp.status_code == 201
        project_id = create_resp.json()["id"]

        # Step 2: 10-component segmentation
        analyze_resp = client.post(f"/api/v1/projects/{project_id}/analyze")
        assert analyze_resp.status_code == 200
        analyzed = analyze_resp.json()
        assert analyzed["segmentation_engine"] == "opencv_structural_cv"
        assert len(analyzed["detected_components"]) == 10
        assert (MASK_DIR / Path(analyzed["segmentation_overlay_url"]).name).is_file()

        # Manual mask correction on "gates" component
        gate_mask = Image.new("L", (560, 420), 0)
        ImageDraw.Draw(gate_mask).rectangle([360, 305, 495, 355], fill=255)
        mask_buf = io.BytesIO()
        gate_mask.save(mask_buf, format="PNG")
        mask_b64 = "data:image/png;base64," + base64.b64encode(mask_buf.getvalue()).decode("ascii")

        mask_resp = client.put(
            f"/api/v1/projects/{project_id}/masks",
            json={"component": "gates", "mask_png_base64": mask_b64, "enabled": True},
        )
        assert mask_resp.status_code == 200
        gate_comp = next(c for c in mask_resp.json()["detected_components"] if c["component"] == "gates")
        assert gate_comp["detected"] is True
        assert gate_comp["manually_edited"] is True
        assert gate_comp["linear_length_ft"] > 0

        # Step 3 & 4: Extensive stone cladding & multiple design variants
        prefs = mask_resp.json()["preferences"]
        prefs["generation_mode"] = "local"
        prefs["renovation_scope"] = "extensive"
        prefs["style_id"] = "rustic_stone_brick"
        prefs["components"]["walls"]["material_id"] = "natural_stone_cladding"
        prefs["components"]["walls"]["color_hex"] = "#B79B7D"
        prefs["components"]["railings"]["material_id"] = "toughened_glass_ss"

        assert client.put(f"/api/v1/projects/{project_id}/preferences", json=prefs).status_code == 200

        gen1 = client.post(
            f"/api/v1/projects/{project_id}/generate",
            json={"generation_mode": "local", "renovation_scope": "extensive", "variant_label": "Rustic Extensive"},
        )
        assert gen1.status_code == 200
        v1 = gen1.json()
        assert len(v1["design_variants"]) == 1
        assert v1["generation_engine"] == "local_procedural_preview"
        assert v1["is_ai_image_generated"] is False
        assert v1["ai_limitation_reason"]

        # Generate a second variant ("light" + modern_minimalist) and switch back to option 1
        gen2 = client.post(
            f"/api/v1/projects/{project_id}/generate",
            json={
                "generation_mode": "local",
                "renovation_scope": "light",
                "style_id": "modern_minimalist",
                "variant_label": "Modern Light Refresh",
            },
        )
        assert gen2.status_code == 200
        v2 = gen2.json()
        assert len(v2["design_variants"]) == 2
        first_vid = v2["design_variants"][0]["variant_id"]
        switch_resp = client.patch(
            f"/api/v1/projects/{project_id}",
            json={"active_variant_id": first_vid},
        )
        assert switch_resp.status_code == 200
        assert switch_resp.json()["active_variant_id"] == first_vid

        # Restore rustic stone preference so tile_count is verified on natural_stone_cladding
        assert client.put(f"/api/v1/projects/{project_id}/preferences", json=prefs).status_code == 200

        # Step 6 & 7: Area overrides + tile count + editable material/labor rates
        est_resp = client.post(
            f"/api/v1/projects/{project_id}/estimate",
            json={
                "reference_width_ft": 42.0,
                "area_overrides": {"walls": 500.0},
                "rate_overrides": {
                    "walls": {"material_rate_inr": 210.0, "labor_rate_inr": 100.0}
                },
            },
        )
        assert est_resp.status_code == 200
        est_data = est_resp.json()["estimates"]
        wall_item = next(i for i in est_data["items"] if i["component"] == "walls")
        assert wall_item["area_sqft"] == 500.0
        assert wall_item["is_approximate"] is False
        assert wall_item["tile_count"] == math.ceil((500.0 * 1.12) / 2.0)
        assert wall_item["material_rate_inr"] == 210.0
        assert wall_item["labor_rate_inr"] == 100.0
        assert math.isclose(wall_item["material_cost_inr"], 500.0 * 1.12 * 210.0, rel_tol=1e-4)
        assert math.isclose(wall_item["labor_cost_inr"], 500.0 * 100.0, rel_tol=1e-4)

        # Step 8: PDF report & reopening
        pdf_resp = client.get(f"/api/v1/projects/{project_id}/report")
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"] == "application/pdf"
        assert pdf_resp.content.startswith(b"%PDF-")

        reopened = client.get(f"/api/v1/projects/{project_id}")
        assert reopened.status_code == 200
        assert reopened.json()["current_step"] == 8
        assert reopened.json()["rate_overrides"]["walls"]["material_rate_inr"] == 210.0

        # Cleanup
        del_resp = client.delete(f"/api/v1/projects/{project_id}")
        assert del_resp.status_code == 204
        assert not (UPLOAD_DIR / uploaded["filename"]).exists()
        assert not (REPORT_DIR / f"{project_id}_renovation_report.pdf").exists()
        for variant in v2["design_variants"]:
            assert not (GENERATED_DIR / variant["image_filename"]).exists()
        project_id = None
    finally:
        if project_id:
            client.delete(f"/api/v1/projects/{project_id}")
        (UPLOAD_DIR / uploaded["filename"]).unlink(missing_ok=True)


def test_pitched_roof_bungalow_pipeline(client: TestClient):
    bungalow_bytes = _make_pitched_bungalow_jpg()
    up = client.post(
        "/api/v1/upload",
        files={"file": ("bungalow.jpg", bungalow_bytes, "image/jpeg")},
    )
    assert up.status_code == 201
    uploaded = up.json()
    project_id = None
    try:
        proj = client.post(
            "/api/v1/projects",
            json={
                "image_id": uploaded["image_id"],
                "filename": uploaded["filename"],
                "original_filename": uploaded["original_filename"],
                "file_size": uploaded["file_size"],
                "dimensions": uploaded["dimensions"],
                "reference_width_ft": 32.0,
            },
        ).json()
        project_id = proj["id"]
        analyzed = client.post(f"/api/v1/projects/{project_id}/analyze").json()
        detected_keys = {c["component"] for c in analyzed["detected_components"] if c["detected"]}
        assert "walls" in detected_keys
        assert "roof" in detected_keys
        gen = client.post(
            f"/api/v1/projects/{project_id}/generate",
            json={"generation_mode": "local", "renovation_scope": "moderate"},
        )
        assert gen.status_code == 200
        assert gen.json()["estimates"]["grand_total_inr"] > 0
    finally:
        if project_id:
            client.delete(f"/api/v1/projects/{project_id}")
        (UPLOAD_DIR / uploaded["filename"]).unlink(missing_ok=True)
