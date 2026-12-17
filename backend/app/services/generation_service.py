import base64
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np
from fastapi import HTTPException, status
from PIL import Image

from app.config import (
    CLOUDFLARE_FLUX_MODEL,
    GENERATED_DIR,
    MASK_DIR,
    get_cloudflare_credentials,
)
from app.schemas import (
    ComponentKey,
    DesignVariant,
    DetectedComponent,
    PreferencesPayload,
    RenovationScope,
)
from app.services.catalog_service import (
    build_default_preferences,
    get_material_spec,
    get_style_name,
)

SCOPE_INSTRUCTIONS: dict[RenovationScope, str] = {
    "light": (
        "Perform a LIGHT exterior refresh: repaint walls and parapets cleanly, restore roof finish, "
        "refinish window frames and doors, and preserve existing railings, grills, and structural fixtures."
    ),
    "moderate": (
        "Perform a MODERATE architectural renovation: replace old balcony railings with modern glass/metal balustrades, "
        "upgrade window frames and security grills, add accent stone/brick cladding on key vertical wall bays, "
        "finish pillars cleanly, add parapet coping trim, and refresh entrance door and gate detailing."
    ),
    "extensive": (
        "Perform an EXTENSIVE architectural exterior makeover: apply multi-material facade panels (stone cladding + "
        "vertical timber louver slats), finish balcony soffits with recessed LED downlights, install frameless toughened "
        "glass & SS balcony railings, clad decorative pillars with plinths and capitals, add crisp charcoal parapet/chajja "
        "fascia trim, upgrade window frames, redesign main entrance surround and matching wood-and-steel compound gate, and "
        "add warm architectural wall sconces — while strictly preserving exact building floors, roof shape, window/door positions, "
        "camera perspective, and foreground trees."
    ),
}


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.lstrip("#")
    return (
        int(cleaned[0:2], 16),
        int(cleaned[2:4], 16),
        int(cleaned[4:6], 16),
    )


def _prepare_cloudflare_input(image_path: Path) -> tuple[bytes, int, int]:
    """Resize input image strictly under 512x512px (max 511x511) for Cloudflare Workers AI."""
    with Image.open(image_path) as img:
        rgb = img.convert("RGB")
        rgb.thumbnail((511, 511), Image.Resampling.LANCZOS)
        w, h = rgb.size
        buf = BytesIO()
        rgb.save(buf, format="PNG")
        return buf.getvalue(), w, h


def _build_renovation_prompt(
    components: list[DetectedComponent],
    preferences: PreferencesPayload,
    has_overlay_guide: bool,
    architectural_plan: str | None = None,
) -> str:
    """Create a mask-aware, scope-aware prompt for realistic Gemini architectural renovation."""
    style_name = get_style_name(preferences.style_id)
    scope_text = SCOPE_INSTRUCTIONS.get(
        preferences.renovation_scope,
        SCOPE_INSTRUCTIONS["moderate"],
    )

    changes: list[str] = []
    for comp in components:
        pref = preferences.components.get(comp.component)
        if not comp.detected or not comp.enabled or not pref or not pref.enabled:
            continue
        spec = get_material_spec(comp.component, pref.material_id)
        changes.append(
            f"- {comp.label}: {spec['name']} ({spec['texture']}), color {pref.color_hex}, {pref.finish} finish"
        )

    changes_block = "\n".join(changes) if changes else "- Refresh exterior finishes cleanly."
    guide_note = (
        "Image 1 is the original house exterior photograph to edit. "
        "Image 2 is the color-coded architectural component mask reference showing where each component sits; "
        "output ONLY a photorealistic renovated version of Image 1 (no colored overlays or labels). "
        if has_overlay_guide
        else "Edit Image 1 into a photorealistic renovated house photograph. "
    )
    plan_section = f"\nHouse-specific architectural plan:\n{architectural_plan}\n" if architectural_plan else ""
    notes_part = f"\nUser design notes: {preferences.notes.strip()}" if preferences.notes.strip() else ""

    return (
        f"{guide_note}"
        f"Target architectural style: {style_name}. "
        f"{scope_text}\n"
        "Strict structural constraints: preserve exact house identity, floor count, camera perspective, "
        "wall footprints, roofline shape, window and door locations, driveway, sky, and foreground landscaping.\n"
        f"Component specifications:\n{changes_block}{plan_section}{notes_part}"
    )


async def _generate_with_cloudflare_flux(
    image_path: Path,
    prompt: str,
    target_size: tuple[int, int],
) -> tuple[bytes | None, str | None]:
    """Call Cloudflare Workers AI (@cf/black-forest-labs/flux-2-klein-4b) via multipart FormData."""
    import httpx

    account_id, api_token = get_cloudflare_credentials()
    if not account_id or not api_token:
        return None, "CLOUDFLARE_ACCOUNT_ID or CLOUDFLARE_API_TOKEN not configured in backend/.env."

    img_bytes, req_w, req_h = _prepare_cloudflare_input(image_path)
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{CLOUDFLARE_FLUX_MODEL}"

    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            resp = await client.post(
                url,
                headers={"Authorization": f"Bearer {api_token}"},
                data={
                    "prompt": prompt,
                    "width": str(req_w),
                    "height": str(req_h),
                },
                files={"input_image_0": ("input.png", img_bytes, "image/png")},
            )
    except httpx.HTTPError as exc:
        return None, f"Network error contacting Cloudflare Workers AI: {exc.__class__.__name__}."

    if resp.status_code >= 400:
        detail = resp.text[:280].strip()
        return None, f"Cloudflare Workers AI HTTP {resp.status_code}: {detail}"

    content_type = (resp.headers.get("content-type") or "").lower()
    raw_bytes: bytes | None = None
    if "application/json" in content_type:
        payload = resp.json()
        b64_img = (payload.get("result") or {}).get("image")
        if b64_img:
            raw_bytes = base64.b64decode(b64_img)
    else:
        raw_bytes = resp.content

    if not raw_bytes:
        return None, "Cloudflare Workers AI returned an empty image response."

    with Image.open(BytesIO(raw_bytes)) as gen_img:
        resized = gen_img.convert("RGB").resize(target_size, Image.Resampling.LANCZOS)
        out_buf = BytesIO()
        resized.save(out_buf, format="PNG")
        return out_buf.getvalue(), None


def _create_heightmap_relief(material_id: str, height: int, width: int) -> np.ndarray:
    """Create a procedural heightmap and directional bump shading for tactile 3D surface relief."""
    yy, xx = np.mgrid[0:height, 0:width]
    rng = np.random.default_rng(seed=101)
    hmap = np.zeros((height, width), dtype=np.float32)

    if material_id == "brick_veneer":
        brick_h, brick_w = 13, 32
        row = yy // brick_h
        ox = (row % 2) * (brick_w // 2)
        mortar = ((yy % brick_h) < 2) | (((xx + ox) % brick_w) < 2)
        block_var = (((row * 29 + ((xx + ox) // brick_w) * 17) % 11) - 5).astype(np.float32)
        hmap = 12.0 + block_var * 1.4
        hmap[mortar] = -14.0
    elif material_id in {"natural_stone_cladding", "stone_coping_parapet"}:
        course_h = 20
        row = yy // course_h
        ox = (row % 2) * 26
        joint = ((yy % course_h) < 2) | (((xx + ox) % 52) < 2)
        noise = cv2.GaussianBlur(rng.normal(0.0, 6.0, (height, width)).astype(np.float32), (5, 5), 0)
        hmap = 10.0 + noise
        hmap[joint] = -16.0
    elif material_id == "fluted_stone_wrap":
        hmap = np.sin(xx * 0.60) * 14.0
    elif material_id in {"wood_hpl_cladding", "wpc_deck_cladding", "solid_teak_door", "teak_wood_frame"}:
        seam = (yy % 16) < 2
        grain = np.sin((yy * 0.45) + np.sin(xx * 0.05) * 2.5) * 6.0
        hmap = 6.0 + grain.astype(np.float32)
        hmap[seam] = -15.0
    elif material_id in {"terracotta_clay_tiles", "standing_seam_metal", "architectural_shingles"}:
        if material_id == "standing_seam_metal":
            seam = (xx % 26) < 2
            hmap[seam] = -18.0
        elif material_id == "terracotta_clay_tiles":
            hmap = np.sin(xx * 0.38) * 12.0
            hmap[(yy % 22) < 2] = -14.0
        else:
            course = (yy % 14) < 2
            tab = ((xx + (yy // 14) * 15) % 30) < 2
            hmap[course | tab] = -13.0
    elif material_id in {"textured_stucco", "architectural_concrete", "decorative_cornice_parapet"}:
        hmap = cv2.GaussianBlur(rng.normal(0.0, 5.5, (height, width)).astype(np.float32), (3, 3), 0)

    gx = cv2.Sobel(hmap, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(hmap, cv2.CV_32F, 0, 1, ksize=3)
    return np.clip(-(gx * 0.35 + gy * 0.45) + hmap * 0.45, -26.0, 26.0)


def _draw_structural_details(
    rgb: np.ndarray,
    masks: dict[ComponentKey, np.ndarray],
    preferences: PreferencesPayload,
) -> np.ndarray:
    """Apply procedural structural overlays inside detected masks for the non-AI local preview."""
    out = rgb.copy()
    scope = preferences.renovation_scope
    if scope == "light":
        return out

    height, width, _ = out.shape

    railing_mask = masks.get("railings")
    railing_pref = preferences.components.get("railings")
    if railing_mask is not None and np.any(railing_mask) and railing_pref and railing_pref.enabled:
        r_rgb = _hex_to_rgb(railing_pref.color_hex)
        num_l, _, stats, _ = cv2.connectedComponentsWithStats(railing_mask.astype(np.uint8), connectivity=8)
        overlay_layer = out.copy()
        for lid in range(1, num_l):
            x, y, w, h, area = stats[lid]
            if area < 90 or w < 12 or h < 6:
                continue
            if railing_pref.material_id == "toughened_glass_ss":
                cv2.rectangle(overlay_layer, (x, y), (x + w, y + h), (165, 200, 220), thickness=-1)
                cv2.line(overlay_layer, (x, y + 2), (x + w, y + 2), (215, 222, 230), thickness=max(2, h // 9))
                cv2.line(overlay_layer, (x, y + h - 2), (x + w, y + h - 2), (180, 190, 200), thickness=max(2, h // 10))
                step_x = max(18, w // max(3, w // 28))
                for px in range(x, x + w, step_x):
                    cv2.line(overlay_layer, (px, y), (px, y + h), (195, 205, 215), thickness=2)
                cv2.line(overlay_layer, (x + w // 6, y + h), (x + w // 3, y), (235, 248, 255), thickness=2)
            elif railing_pref.material_id == "wpc_louvers_railing":
                cv2.line(overlay_layer, (x, y + 2), (x + w, y + 2), r_rgb, thickness=max(2, h // 8))
                step_x = max(6, w // max(6, w // 9))
                for px in range(x, x + w, step_x):
                    cv2.line(overlay_layer, (px, y + 2), (px, y + h - 1), r_rgb, thickness=max(2, step_x // 3))
            else:
                cv2.line(overlay_layer, (x, y + 2), (x + w, y + 2), r_rgb, thickness=max(2, h // 7))
                cv2.line(overlay_layer, (x, y + h - 2), (x + w, y + h - 2), r_rgb, thickness=max(2, h // 8))
                step_x = max(8, w // max(6, w // 12))
                for px in range(x, x + w, step_x):
                    cv2.line(overlay_layer, (px, y + 2), (px, y + h - 2), r_rgb, thickness=2)

        blend = 0.68 if scope == "moderate" else 0.80
        m3 = railing_mask[:, :, None]
        out = np.where(m3, np.clip(out * (1.0 - blend) + overlay_layer * blend, 0, 255).astype(np.uint8), out)

    win_mask = masks.get("windows")
    win_pref = preferences.components.get("windows")
    grill_mask = masks.get("grills")
    grill_pref = preferences.components.get("grills")

    if win_mask is not None and np.any(win_mask) and win_pref and win_pref.enabled:
        frame_rgb = _hex_to_rgb(win_pref.color_hex)
        contours, _ = cv2.findContours(win_mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(out, contours, -1, frame_rgb, thickness=3)

    if grill_mask is not None and np.any(grill_mask) and grill_pref and grill_pref.enabled:
        g_rgb = _hex_to_rgb(grill_pref.color_hex)
        num_g, _, g_stats, _ = cv2.connectedComponentsWithStats(grill_mask.astype(np.uint8), connectivity=8)
        g_layer = out.copy()
        for lid in range(1, num_g):
            x, y, w, h, area = g_stats[lid]
            if area < 50:
                continue
            step_y = max(6, h // 5)
            for py in range(y + step_y // 2, y + h, step_y):
                cv2.line(g_layer, (x, py), (x + w, py), g_rgb, thickness=1)
            if grill_pref.material_id == "ornate_wrought_iron_grill":
                step_x = max(8, w // 4)
                for px in range(x + step_x // 2, x + w, step_x):
                    cv2.line(g_layer, (px, y), (px, y + h), g_rgb, thickness=1)
        m3 = grill_mask[:, :, None]
        out = np.where(m3, np.clip(out * 0.35 + g_layer * 0.65, 0, 255).astype(np.uint8), out)

    pillar_mask = masks.get("pillars")
    pillar_pref = preferences.components.get("pillars")
    if pillar_mask is not None and np.any(pillar_mask) and pillar_pref and pillar_pref.enabled:
        p_rgb = _hex_to_rgb(pillar_pref.color_hex)
        trim_col = tuple(max(0, c - 38) for c in p_rgb)
        num_p, _, p_stats, _ = cv2.connectedComponentsWithStats(pillar_mask.astype(np.uint8), connectivity=8)
        p_layer = out.copy()
        for lid in range(1, num_p):
            x, y, w, h, area = p_stats[lid]
            if area < 80 or h < 20:
                continue
            cap_h = max(4, h // 12)
            cv2.rectangle(p_layer, (x, y), (x + w, y + cap_h), trim_col, thickness=-1)
            cv2.rectangle(p_layer, (x, y + h - cap_h), (x + w, y + h), trim_col, thickness=-1)
        m3 = pillar_mask[:, :, None]
        out = np.where(m3, np.clip(out * 0.35 + p_layer * 0.65, 0, 255).astype(np.uint8), out)

    parapet_mask = masks.get("parapets")
    parapet_pref = preferences.components.get("parapets")
    if parapet_mask is not None and np.any(parapet_mask) and parapet_pref and parapet_pref.enabled:
        coping_col = tuple(max(0, c - 30) for c in _hex_to_rgb(parapet_pref.color_hex))
        contours, _ = cv2.findContours(parapet_mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(out, contours, -1, coping_col, thickness=2)

    door_mask = masks.get("doors")
    door_pref = preferences.components.get("doors")
    if door_mask is not None and np.any(door_mask) and door_pref and door_pref.enabled and scope == "extensive":
        arch_col = tuple(min(255, c + 35) for c in _hex_to_rgb(door_pref.color_hex))
        contours, _ = cv2.findContours(door_mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(out, contours, -1, arch_col, thickness=3)

    gate_mask = masks.get("gates")
    gate_pref = preferences.components.get("gates")
    if gate_mask is not None and np.any(gate_mask) and gate_pref and gate_pref.enabled:
        gt_rgb = _hex_to_rgb(gate_pref.color_hex)
        num_gt, _, gt_stats, _ = cv2.connectedComponentsWithStats(gate_mask.astype(np.uint8), connectivity=8)
        gt_layer = out.copy()
        for lid in range(1, num_gt):
            x, y, w, h, area = gt_stats[lid]
            if area < 120:
                continue
            if gate_pref.material_id == "wood_metal_combo_gate":
                step_y = max(7, h // 8)
                for py in range(y + 4, y + h - 4, step_y):
                    cv2.line(gt_layer, (x, py), (x + w, py), gt_rgb, thickness=max(2, step_y // 2))
            else:
                step_x = max(8, w // 14)
                for px in range(x + 3, x + w - 3, step_x):
                    cv2.line(gt_layer, (px, y + 2), (px, y + h - 2), gt_rgb, thickness=2)
                cv2.rectangle(gt_layer, (x, y), (x + w, y + h), gt_rgb, thickness=3)
        m3 = gate_mask[:, :, None]
        out = np.where(m3, np.clip(out * 0.30 + gt_layer * 0.70, 0, 255).astype(np.uint8), out)

    return out[:height, :width]


def _generate_local_procedural_preview(
    image_path: Path,
    components: list[DetectedComponent],
    preferences: PreferencesPayload,
) -> bytes:
    """Render a non-AI procedural CV preview using component masks and LAB shading."""
    with Image.open(image_path) as img:
        rgb = np.array(img.convert("RGB"))

    height, width, _ = rgb.shape
    orig_lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    out_lab = orig_lab.copy()

    scope_boost = {"light": 0.78, "moderate": 1.0, "extensive": 1.18}[preferences.renovation_scope]
    strength = min(0.95, float(preferences.ai_strength) * scope_boost)

    ordered_keys: list[ComponentKey] = [
        "walls",
        "parapets",
        "roof",
        "balconies",
        "pillars",
        "railings",
        "windows",
        "grills",
        "doors",
        "gates",
    ]
    comp_map = {comp.component: comp for comp in components}
    loaded_masks: dict[ComponentKey, np.ndarray] = {}

    for comp_key in ordered_keys:
        comp = comp_map.get(comp_key)
        pref = preferences.components.get(comp_key)
        if not comp or not comp.detected or not comp.enabled or not pref or not pref.enabled:
            continue
        if not comp.mask_filename:
            continue

        mask_path = MASK_DIR / comp.mask_filename
        if not mask_path.is_file():
            continue

        mask_gray = cv2.imread(str(mask_path), cv2.IMREAD_GRAYSCALE)
        if mask_gray is None:
            continue
        if mask_gray.shape != (height, width):
            mask_gray = cv2.resize(mask_gray, (width, height), interpolation=cv2.INTER_NEAREST)

        loaded_masks[comp_key] = mask_gray > 127
        alpha = cv2.GaussianBlur(mask_gray.astype(np.float32) / 255.0, (5, 5), 0)
        alpha = np.clip(alpha, 0.0, 1.0)
        if np.max(alpha) <= 0.0:
            continue

        r, g, b = _hex_to_rgb(pref.color_hex)
        swatch_rgb = np.array([[[r, g, b]]], dtype=np.uint8)
        swatch_lab = cv2.cvtColor(swatch_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)[0, 0]

        relief_shade = (
            _create_heightmap_relief(pref.material_id, height, width)
            if preferences.renovation_scope != "light" or comp_key in {"roof", "walls"}
            else np.zeros((height, width), dtype=np.float32)
        )

        orig_l = orig_lab[:, :, 0]
        region = alpha > 0.2
        l_delta = (swatch_lab[0] - float(np.mean(orig_l[region]))) * (0.48 * strength) if np.any(region) else 0.0
        target_l = np.clip(orig_l + l_delta + relief_shade * (0.75 + 0.35 * strength), 0.0, 255.0)

        chroma_blend = 0.58 + 0.36 * strength if comp_key not in {"windows"} else 0.32 + 0.25 * strength
        chroma_blend = min(0.95, chroma_blend)
        target_a = orig_lab[:, :, 1] * (1.0 - chroma_blend) + swatch_lab[1] * chroma_blend
        target_b = orig_lab[:, :, 2] * (1.0 - chroma_blend) + swatch_lab[2] * chroma_blend

        alpha_3 = alpha[:, :, None]
        target_lab = np.stack([target_l, target_a, target_b], axis=2)
        out_lab = out_lab * (1.0 - alpha_3) + target_lab * alpha_3

    composited_rgb = cv2.cvtColor(np.clip(out_lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB)
    detailed_rgb = _draw_structural_details(composited_rgb, loaded_masks, preferences)

    buf = BytesIO()
    Image.fromarray(detailed_rgb).save(buf, format="PNG")
    return buf.getvalue()


async def generate_renovated_visualization(
    project_id: str,
    image_path: Path,
    overlay_filename: str | None,
    components: list[DetectedComponent],
    preferences: PreferencesPayload | None,
    variant_label: str | None = None,
) -> dict[str, object]:
    """Generate a renovated exterior via Cloudflare Workers AI or report limitation honestly."""
    prefs = preferences or build_default_preferences()
    overlay_path = MASK_DIR / overlay_filename if overlay_filename else None

    mode = prefs.generation_mode
    architectural_plan = None

    prompt = _build_renovation_prompt(
        components=components,
        preferences=prefs,
        has_overlay_guide=bool(overlay_path and overlay_path.is_file()),
        architectural_plan=architectural_plan,
    )

    with Image.open(image_path) as img:
        target_size = img.size

    GENERATED_DIR.mkdir(parents=True, exist_ok=True)
    variant_id = uuid4().hex[:10]
    output_filename = f"{project_id}_variant_{variant_id}.png"
    output_path = GENERATED_DIR / output_filename

    is_ai_image_generated = False
    ai_limitation_reason: str | None = None
    engine = "local_procedural_preview"
    note = ""
    image_bytes: bytes | None = None

    if mode in ("auto", "gemini"):
        cf_bytes, cf_error = await _generate_with_cloudflare_flux(
            image_path=image_path,
            prompt=prompt,
            target_size=target_size,
        )
        if cf_bytes:
            image_bytes = cf_bytes
            engine = "cloudflare_flux_2_klein"
            is_ai_image_generated = True
            note = f"Genuine AI image-to-image renovation generated via Cloudflare Workers AI ({prefs.renovation_scope} scope)."
        else:
            ai_limitation_reason = (
                f"Cloudflare Workers AI image-to-image failed or is unconfigured ({cf_error}). "
                "Verify CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN in backend/.env."
            )
            if mode == "gemini":
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=ai_limitation_reason,
                )
            note = (
                "Procedural OpenCV preview only (NOT AI-generated): Cloudflare Workers AI is unavailable."
            )
    else:
        ai_limitation_reason = (
            "Local procedural CV preview selected by user — this uses OpenCV/LAB mask compositing, "
            "not generative AI image-to-image editing."
        )
        note = f"Procedural OpenCV preview ({prefs.renovation_scope} scope — not AI-generated)."

    if image_bytes is None:
        image_bytes = _generate_local_procedural_preview(image_path, components, prefs)

    output_path.write_bytes(image_bytes)

    label = (
        variant_label.strip()
        if variant_label and variant_label.strip()
        else f"{get_style_name(prefs.style_id)} ({prefs.renovation_scope.title()})"
    )

    variant = DesignVariant(
        variant_id=variant_id,
        label=label,
        style_id=prefs.style_id,
        renovation_scope=prefs.renovation_scope,
        image_filename=output_filename,
        image_url=f"/storage/generated/{output_filename}",
        engine=engine,
        is_ai_image_generated=is_ai_image_generated,
        ai_limitation_reason=ai_limitation_reason,
        architectural_plan=architectural_plan,
        prompt=prompt,
        note=note,
        created_at=datetime.now(timezone.utc).isoformat(),
    )

    return {
        "filename": output_filename,
        "engine": engine,
        "is_ai_image_generated": is_ai_image_generated,
        "ai_limitation_reason": ai_limitation_reason,
        "architectural_plan": architectural_plan,
        "prompt": prompt,
        "note": note,
        "variant": variant,
    }
