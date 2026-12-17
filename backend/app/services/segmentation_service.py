import base64
import threading
from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from app.config import MASK_DIR, SEGFORMER_MODEL_NAME
from app.schemas import ComponentKey, DetectedComponent
from app.services.estimation_service import refresh_component_areas

COMPONENT_CONFIG: list[tuple[ComponentKey, str, list[int]]] = [
    ("walls", "Exterior Walls", [59, 139, 214]),           # Blue
    ("roof", "Roof & Overhangs", [217, 119, 6]),          # Amber
    ("parapets", "Parapets & Cornices", [245, 158, 11]),  # Gold
    ("windows", "Windows", [14, 165, 233]),               # Cyan
    ("grills", "Window Grills", [99, 102, 241]),          # Indigo
    ("doors", "Doors & Main Entry", [22, 163, 74]),       # Green
    ("pillars", "Pillars & Columns", [147, 51, 234]),     # Purple
    ("balconies", "Balconies & Slabs", [236, 72, 153]),   # Pink
    ("railings", "Balcony Railings", [244, 63, 94]),      # Rose
    ("gates", "Compound Gates", [20, 184, 166]),          # Teal
]

_MODEL_LOCK = threading.Lock()
_CACHED_PROCESSOR = None
_CACHED_MODEL = None
_MODEL_LOAD_FAILED = False


def _load_segformer():
    """Lazy-load SegFormer ADE20K processor and model once per process."""
    global _CACHED_PROCESSOR, _CACHED_MODEL, _MODEL_LOAD_FAILED
    if _CACHED_MODEL is not None and _CACHED_PROCESSOR is not None:
        return _CACHED_PROCESSOR, _CACHED_MODEL
    if _MODEL_LOAD_FAILED:
        return None, None

    with _MODEL_LOCK:
        if _CACHED_MODEL is not None and _CACHED_PROCESSOR is not None:
            return _CACHED_PROCESSOR, _CACHED_MODEL
        if _MODEL_LOAD_FAILED:
            return None, None
        try:
            try:
                from transformers import (
                    SegformerForSemanticSegmentation,
                    SegformerImageProcessorPil as ImageProcessorCls,
                )
            except ImportError:
                from transformers import (
                    SegformerForSemanticSegmentation,
                    SegformerImageProcessor as ImageProcessorCls,
                )

            try:
                processor = ImageProcessorCls.from_pretrained(
                    SEGFORMER_MODEL_NAME,
                    local_files_only=True,
                )
                model = SegformerForSemanticSegmentation.from_pretrained(
                    SEGFORMER_MODEL_NAME,
                    local_files_only=True,
                )
            except Exception:
                processor = ImageProcessorCls.from_pretrained(SEGFORMER_MODEL_NAME)
                model = SegformerForSemanticSegmentation.from_pretrained(SEGFORMER_MODEL_NAME)
            model.eval()
            _CACHED_PROCESSOR = processor
            _CACHED_MODEL = model
            return processor, model
        except Exception:
            _MODEL_LOAD_FAILED = True
            return None, None


def _find_label_ids(id2label: dict[int, str], keywords: set[str]) -> set[int]:
    """Match ADE20K class IDs whose normalized label matches any keyword."""
    matched: set[int] = set()
    for idx, label in id2label.items():
        tokens = {part.strip().lower() for part in str(label).replace(",", ";").split(";")}
        if tokens & keywords:
            matched.add(int(idx))
    return matched


def _clean_binary_mask(mask: np.ndarray, kernel_size: int = 5, min_area: int = 60) -> np.ndarray:
    """Apply morphological cleanup and remove tiny disconnected noise specks."""
    if not np.any(mask):
        return mask
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_size, kernel_size))
    cleaned = cv2.morphologyEx(mask.astype(np.uint8) * 255, cv2.MORPH_CLOSE, kernel)
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, kernel)

    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(cleaned, connectivity=8)
    filtered = np.zeros(mask.shape, dtype=bool)
    for label_id in range(1, num_labels):
        if int(stats[label_id, cv2.CC_STAT_AREA]) >= min_area:
            filtered |= labels == label_id
    return filtered


def _keep_primary_building(building_mask: np.ndarray, exclusion_mask: np.ndarray, image_area: int) -> np.ndarray:
    """Retain significant building structures while respecting foreground occlusions (trees/cars)."""
    if not np.any(building_mask):
        return building_mask

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    closed = cv2.morphologyEx(building_mask.astype(np.uint8) * 255, cv2.MORPH_CLOSE, kernel)
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(closed, connectivity=8)

    min_building_area = max(400, int(image_area * 0.03))
    areas = [int(stats[lid, cv2.CC_STAT_AREA]) for lid in range(1, num_labels)]
    max_area = max(areas) if areas else 0
    primary = np.zeros(building_mask.shape, dtype=bool)
    for label_id in range(1, num_labels):
        area = int(stats[label_id, cv2.CC_STAT_AREA])
        # Keep main building and large connected wings, drop narrow neighbor slivers at edges
        if area >= max(min_building_area, int(max_area * 0.22)):
            primary |= labels == label_id

    if not np.any(primary):
        return building_mask

    contours, _ = cv2.findContours(
        primary.astype(np.uint8),
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE,
    )
    filled = np.zeros(building_mask.shape, dtype=np.uint8)
    cv2.drawContours(filled, contours, -1, 1, thickness=cv2.FILLED)
    # Keep foreground exclusions (e.g. tree canopy or parked car in front of wall) out of the wall mask
    return filled.astype(bool) & ~exclusion_mask


def _refine_roof_and_parapets(
    rgb: np.ndarray,
    building_mask: np.ndarray,
    ade_roof_mask: np.ndarray,
    bbox: tuple[int, int, int, int],
) -> tuple[np.ndarray, np.ndarray]:
    """Detect pitched roofs/overhangs and flat-roof parapet coping walls."""
    bx, by, bw, bh = bbox
    height, _ = building_mask.shape
    roof = _clean_binary_mask(ade_roof_mask & building_mask, kernel_size=5, min_area=140)

    top_band_end = min(height, by + max(20, int(bh * 0.30)))
    mid_start = min(height, by + int(bh * 0.35))
    mid_end = min(height, by + int(bh * 0.72))

    mid_wall = np.zeros_like(building_mask)
    mid_wall[mid_start:mid_end, bx : bx + bw] = building_mask[mid_start:mid_end, bx : bx + bw]

    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    sobel_x = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
    sobel_y = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))

    if np.sum(mid_wall) >= 100 and np.sum(roof) < max(350, int(np.sum(building_mask) * 0.06)):
        lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
        # Use chrominance (A, B) channels so shadowed concrete isn't mistaken for a roof
        wall_median_ab = np.median(lab[mid_wall][:, 1:], axis=0)
        dist_ab = np.linalg.norm(lab[:, :, 1:] - wall_median_ab, axis=2)

        top_region = np.zeros_like(building_mask)
        top_region[by:top_band_end, bx : bx + bw] = building_mask[by:top_band_end, bx : bx + bw]
        distinct_top = top_region & (dist_ab > 16.0)
        roof = _clean_binary_mask(roof | distinct_top, kernel_size=7, min_area=max(300, int(bw * bh * 0.025)))

    # Identify parapet wall/coping band along upper flat roofline or just beneath roof overhang
    parapet_zone = np.zeros_like(building_mask)
    if np.any(roof):
        ys_r, _ = np.where(roof)
        roof_bottom = int(np.percentile(ys_r, 85))
        p_start = max(by, roof_bottom - max(6, int(bh * 0.03)))
        p_end = min(height, roof_bottom + max(14, int(bh * 0.09)))
        parapet_zone[p_start:p_end, bx : bx + bw] = (
            building_mask[p_start:p_end, bx : bx + bw]
            & ~roof[p_start:p_end, bx : bx + bw]
        )
    elif bh >= 60:
        p_end = min(height, by + max(14, int(bh * 0.12)))
        parapet_zone[by:p_end, bx : bx + bw] = building_mask[by:p_end, bx : bx + bw]

    # Parapet bands show stronger horizontal coping lines than vertical features
    horiz_strong = (sobel_y > np.percentile(sobel_y, 70)) & (sobel_y >= sobel_x * 0.9)
    parapet_seed = parapet_zone & (horiz_strong | (np.arange(height)[:, None] <= by + max(12, int(bh * 0.08))))
    parapets = _clean_binary_mask(parapet_seed, kernel_size=5, min_area=max(120, int(bw * bh * 0.008)))
    if not np.any(parapets) and np.sum(parapet_zone) > 150:
        parapets = _clean_binary_mask(parapet_zone, kernel_size=5, min_area=150)

    parapets = parapets & ~roof
    return roof, parapets


def _refine_windows_grills_and_doors(
    rgb: np.ndarray,
    building_mask: np.ndarray,
    roof_mask: np.ndarray,
    parapet_mask: np.ndarray,
    ade_window_mask: np.ndarray,
    ade_door_mask: np.ndarray,
    bbox: tuple[int, int, int, int],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Extract windows, security grills inside window zones, and entrance doors."""
    bx, by, bw, bh = bbox
    facade_area = max(1, int(np.sum(building_mask)))
    top_excl = roof_mask | parapet_mask

    windows = _clean_binary_mask(ade_window_mask & building_mask & ~top_excl, kernel_size=3, min_area=50)
    doors = _clean_binary_mask(ade_door_mask & building_mask & ~top_excl, kernel_size=5, min_area=100)

    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 40, 130)
    edges_dil = cv2.dilate(edges, np.ones((3, 3), dtype=np.uint8), iterations=1)
    contours, _ = cv2.findContours(edges_dil, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)

    facade_median_lum = float(np.median(gray[building_mask])) if np.any(building_mask) else 128.0
    extra_win = np.zeros_like(building_mask, dtype=np.uint8)
    extra_door = np.zeros_like(doors, dtype=np.uint8)

    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        rect_area = w * h
        if rect_area < max(90, int(facade_area * 0.0015)) or rect_area > int(facade_area * 0.10):
            continue
        if x < bx or y < by or (x + w) > (bx + bw) or (y + h) > (by + bh):
            continue
        if np.mean(building_mask[y : y + h, x : x + w]) < 0.78:
            continue
        if np.mean(top_excl[y : y + h, x : x + w]) > 0.35:
            continue

        contour_area = cv2.contourArea(contour)
        if contour_area / float(rect_area) < 0.58:
            continue

        aspect = w / float(h)
        roi_lum = float(np.mean(gray[y : y + h, x : x + w]))
        is_darker = roi_lum < facade_median_lum * 0.90
        near_bottom = (y + h) >= (by + int(bh * 0.68))

        if not np.any(doors) and near_bottom and 0.28 <= aspect <= 0.75 and h >= bh * 0.13 and is_darker:
            cv2.rectangle(extra_door, (x, y), (x + w, y + h), 1, thickness=-1)
        elif 0.35 <= aspect <= 2.6 and is_darker and h < bh * 0.38:
            overlap = np.mean(windows[y : y + h, x : x + w] | doors[y : y + h, x : x + w])
            if overlap < 0.35:
                cv2.rectangle(extra_win, (x, y), (x + w, y + h), 1, thickness=-1)

    windows = _clean_binary_mask((windows | extra_win.astype(bool)) & ~top_excl, kernel_size=3, min_area=60)
    if not np.any(doors):
        doors = _clean_binary_mask(extra_door.astype(bool) & ~top_excl, kernel_size=5, min_area=120)

    windows = windows & ~doors

    # Detect window grills via repetitive internal bar/lattice edge energy inside window regions
    grills = np.zeros_like(building_mask)
    if np.any(windows):
        num_w, w_labels, w_stats, _ = cv2.connectedComponentsWithStats(windows.astype(np.uint8), connectivity=8)
        for wid in range(1, num_w):
            x, y, w, h, area = w_stats[wid]
            if area < 100:
                continue
            win_roi = w_labels[y : y + h, x : x + w] == wid
            edge_density = float(np.mean(edges[y : y + h, x : x + w][win_roi] > 0))
            if edge_density >= 0.08:
                # Represent inner grill frame/bar coverage over that window opening
                grill_box = np.zeros_like(win_roi)
                pad_x = max(1, w // 10)
                pad_y = max(1, h // 10)
                grill_box[pad_y : max(pad_y + 1, h - pad_y), pad_x : max(pad_x + 1, w - pad_x)] = True
                grills[y : y + h, x : x + w] |= win_roi & grill_box

    grills = _clean_binary_mask(grills, kernel_size=3, min_area=50)
    return windows, grills, doors


def _refine_pillars_balconies_railings_gates(
    rgb: np.ndarray,
    building_mask: np.ndarray,
    seg_map: np.ndarray,
    groups: dict[str, set[int]],
    occupied: np.ndarray,
    bbox: tuple[int, int, int, int],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Extract pillars, balcony slabs/alcoves, balcony railings, and ground-level gates."""
    bx, by, bw, bh = bbox
    height, width = building_mask.shape

    ade_pillar = np.isin(seg_map, list(groups["pillar"]))
    ade_balcony = np.isin(seg_map, list(groups["balcony"]))
    ade_railing = np.isin(seg_map, list(groups["railing"]))
    ade_gate = np.isin(seg_map, list(groups["gate"]))

    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    sobel_x = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
    sobel_y = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))

    # 1. Pillars
    pillars = _clean_binary_mask(ade_pillar & building_mask & ~occupied, kernel_size=3, min_area=70)
    if not np.any(pillars) and bh >= 90:
        vert_edges = (sobel_x > np.percentile(sobel_x, 85)) & (sobel_x > sobel_y * 1.35)
        vert_edges &= building_mask & ~occupied
        v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, max(14, int(bh * 0.14))))
        v_bands = cv2.morphologyEx(vert_edges.astype(np.uint8) * 255, cv2.MORPH_CLOSE, v_kernel)
        num_labels, _, stats, _ = cv2.connectedComponentsWithStats(v_bands, connectivity=8)
        cand = np.zeros_like(building_mask)
        for lid in range(1, num_labels):
            x, y, w, h, _ = stats[lid]
            inside_margins = (x >= bx + int(bw * 0.06)) and ((x + w) <= bx + int(bw * 0.94))
            if inside_margins and h >= bh * 0.20 and 4 <= w <= bw * 0.11 and h / float(max(1, w)) >= 2.6:
                cand[y : y + h, x : x + w] |= building_mask[y : y + h, x : x + w]
        pillars = _clean_binary_mask(cand & ~occupied, kernel_size=3, min_area=90)

    # 2. Railings (open-bar horizontal balustrade strip, not solid concrete slab)
    upper_facade = np.zeros_like(building_mask)
    upper_start = by + int(bh * 0.24)
    upper_limit = min(height, by + int(bh * 0.58))
    upper_facade[upper_start:upper_limit, bx : bx + bw] = building_mask[
        upper_start:upper_limit, bx : bx + bw
    ]

    railings = _clean_binary_mask(
        ade_railing & upper_facade & ~occupied & ~pillars,
        kernel_size=5,
        min_area=90,
    )
    if not np.any(railings) and bh >= 110:
        horiz_edges = (sobel_y > np.percentile(sobel_y, 82)) & (sobel_y > sobel_x * 0.85)
        horiz_edges &= upper_facade & ~occupied
        h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(19, int(bw * 0.10)), 3))
        h_bands = cv2.morphologyEx(horiz_edges.astype(np.uint8) * 255, cv2.MORPH_CLOSE, h_kernel)
        v_fill = cv2.getStructuringElement(cv2.MORPH_RECT, (3, max(9, int(bh * 0.035))))
        h_bands = cv2.morphologyEx(h_bands, cv2.MORPH_CLOSE, v_fill)
        num_labels, _, stats, _ = cv2.connectedComponentsWithStats(h_bands, connectivity=8)
        cand = np.zeros_like(building_mask)
        for lid in range(1, num_labels):
            x, y, w, h, _ = stats[lid]
            if w >= bw * 0.14 and 6 <= h <= bh * 0.12 and w / float(max(1, h)) >= 2.2:
                cand[y : y + h, x : x + w] |= building_mask[y : y + h, x : x + w]
        railings = _clean_binary_mask(cand & ~occupied & ~pillars, kernel_size=3, min_area=140)

    # 3. Balconies (slab/fascia strip supporting detected railings, or ADE20K balcony)
    balconies = _clean_binary_mask(
        ade_balcony & upper_facade & ~occupied & ~pillars & ~railings,
        kernel_size=5,
        min_area=120,
    )
    if not np.any(balconies) and np.any(railings):
        slab_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, max(8, int(bh * 0.05))))
        dilated = cv2.dilate(railings.astype(np.uint8) * 255, slab_kernel) > 0
        balconies = _clean_binary_mask(
            dilated & upper_facade & ~occupied & ~pillars & ~railings,
            kernel_size=5,
            min_area=120,
        )

    # 4. Compound / Entrance Gates (bottom 34% darker slatted compound gate)
    lower_zone = np.zeros((height, width), dtype=bool)
    lower_zone[int(height * 0.66) :, :] = True
    horiz_slats = (sobel_y > np.percentile(sobel_y, 82)) & (sobel_y > sobel_x * 1.2)
    slat_density = cv2.blur(horiz_slats.astype(np.float32), (19, 9)) > 0.14
    darker_metal = (
        gray < float(np.median(gray[building_mask])) * 0.85
        if np.any(building_mask)
        else (gray < 120)
    )
    gate_seed = (ade_gate | (slat_density & darker_metal)) & lower_zone & building_mask & ~pillars
    g_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 5))
    gate_closed = cv2.morphologyEx(gate_seed.astype(np.uint8) * 255, cv2.MORPH_CLOSE, g_kernel)
    num_g, g_labels, g_stats, _ = cv2.connectedComponentsWithStats(gate_closed, connectivity=8)
    gates = np.zeros_like(building_mask)
    for lid in range(1, num_g):
        x, y, w, h, area = g_stats[lid]
        touches_ground = (y + h) >= int(height * 0.86)
        if touches_ground and w >= bw * 0.12 and h >= bh * 0.10 and area >= max(300, int(bw * bh * 0.012)):
            gates |= g_labels == lid
    gates = _clean_binary_mask(gates, kernel_size=5, min_area=300)

    return pillars, balconies, railings, gates


def _fallback_opencv_segmentation(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, dict[str, set[int]]]:
    """Deterministic OpenCV fallback if SegFormer weights are unavailable offline."""
    h, w, _ = rgb.shape
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)

    is_sky = (np.arange(h)[:, None] < h * 0.45) & (hsv[:, :, 2] > 140) & (
        (hsv[:, :, 1] < 60) | ((hsv[:, :, 0] >= 85) & (hsv[:, :, 0] <= 135))
    )
    is_green = (hsv[:, :, 0] >= 32) & (hsv[:, :, 0] <= 88) & (hsv[:, :, 1] > 45)
    is_ground = np.arange(h)[:, None] > h * 0.88

    building = _keep_primary_building(~(is_sky | is_green | is_ground), is_green | is_sky, h * w)
    seg_map = np.zeros((h, w), dtype=np.int32)
    seg_map[building] = 1
    conf_map = np.full((h, w), 0.72, dtype=np.float32)
    groups = {
        "building": {1},
        "roof": set(),
        "window": set(),
        "door": set(),
        "pillar": set(),
        "balcony": set(),
        "railing": set(),
        "gate": set(),
        "exclude": set(),
    }
    return seg_map, conf_map, groups


def _run_segformer_inference(
    rgb: np.ndarray,
) -> tuple[str, np.ndarray, np.ndarray, dict[str, set[int]]]:
    """Run SegFormer ADE20K inference or fall back cleanly to OpenCV structural segmentation."""
    processor, model = _load_segformer()
    if processor is None or model is None:
        seg_map, conf_map, groups = _fallback_opencv_segmentation(rgb)
        return "opencv_structural_cv", seg_map, conf_map, groups

    import torch
    import torch.nn.functional as F

    pil_img = Image.fromarray(rgb)
    inputs = processor(images=pil_img, return_tensors="pt")
    with torch.no_grad():
        outputs = model(**inputs)
        logits = outputs.logits
        upsampled = F.interpolate(
            logits,
            size=(rgb.shape[0], rgb.shape[1]),
            mode="bilinear",
            align_corners=False,
        )
        probs = torch.softmax(upsampled, dim=1)
        max_probs, pred_ids = probs.max(dim=1)

    seg_map = pred_ids[0].cpu().numpy().astype(np.int32)
    conf_map = max_probs[0].cpu().numpy().astype(np.float32)
    id2label = model.config.id2label

    groups = {
        "building": _find_label_ids(id2label, {"building", "house", "wall", "skyscraper", "tower"}),
        "roof": _find_label_ids(id2label, {"roof", "awning", "canopy", "ceiling"}),
        "window": _find_label_ids(id2label, {"windowpane", "window"}),
        "door": _find_label_ids(id2label, {"door"}),
        "pillar": _find_label_ids(id2label, {"column", "pillar"}),
        "balcony": _find_label_ids(id2label, {"balcony", "porch"}),
        "railing": _find_label_ids(id2label, {"railing", "bannister"}),
        "gate": _find_label_ids(id2label, {"gate", "fence"}),
        "exclude": _find_label_ids(
            id2label,
            {"sky", "tree", "grass", "plant", "flower", "car", "truck", "road", "sidewalk", "earth", "person"},
        ),
    }
    return "segformer_ade20k_cv", seg_map, conf_map, groups


def _save_overlay_image(
    rgb: np.ndarray,
    masks: dict[ComponentKey, np.ndarray],
    overlay_path: Path,
) -> None:
    """Create a color-coded architectural segmentation overlay image with legend."""
    overlay = rgb.astype(np.float32).copy()

    for comp_key, _, color in COMPONENT_CONFIG:
        mask = masks.get(comp_key)
        if mask is None or not np.any(mask):
            continue
        color_arr = np.array(color, dtype=np.float32)
        overlay[mask] = overlay[mask] * 0.56 + color_arr * 0.44

        contours, _ = cv2.findContours(
            mask.astype(np.uint8),
            cv2.RETR_EXTERNAL,
            cv2.CHAIN_APPROX_SIMPLE,
        )
        cv2.drawContours(overlay, contours, -1, color, thickness=2)

    img_out = Image.fromarray(np.clip(overlay, 0, 255).astype(np.uint8))
    draw = ImageDraw.Draw(img_out, "RGBA")

    active_items = [(k, lbl, col) for k, lbl, col in COMPONENT_CONFIG if masks.get(k) is not None and np.any(masks[k])]
    if active_items:
        pad = 10
        row_h = 19
        box_w = 210
        box_h = pad * 2 + row_h * len(active_items)
        draw.rounded_rectangle([12, 12, 12 + box_w, 12 + box_h], radius=8, fill=(15, 23, 42, 200))
        for idx, (_, label, color) in enumerate(active_items):
            y0 = 12 + pad + idx * row_h
            draw.rectangle([22, y0 + 3, 34, y0 + 15], fill=(color[0], color[1], color[2], 255))
            draw.text((42, y0 + 1), label, fill=(248, 250, 252, 255))

    overlay_path.parent.mkdir(parents=True, exist_ok=True)
    img_out.save(overlay_path, format="PNG")


def _mask_stats(
    mask: np.ndarray,
    conf_map: np.ndarray | None,
    total_building_px: int,
) -> tuple[int, float, int, float, list[int] | None]:
    """Calculate pixel count, area percentage, instance count, confidence, and bbox."""
    px_count = int(np.sum(mask))
    if px_count == 0:
        return 0, 0.0, 0, 0.0, None

    area_pct = round((px_count / float(max(1, total_building_px))) * 100.0, 1)
    confidence = round(float(np.mean(conf_map[mask])), 2) if conf_map is not None else 1.0

    num_labels, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    instances = sum(1 for lid in range(1, num_labels) if int(stats[lid, cv2.CC_STAT_AREA]) >= 40)

    ys, xs = np.where(mask)
    x_min, x_max = int(xs.min()), int(xs.max())
    y_min, y_max = int(ys.min()), int(ys.max())
    bbox = [x_min, y_min, x_max - x_min + 1, y_max - y_min + 1]
    return px_count, area_pct, max(1, instances), confidence, bbox


def analyze_house_exterior(
    project_id: str,
    image_path: Path,
    reference_width_ft: float,
) -> dict[str, object]:
    """Run 10-component architectural segmentation and persist mask artifacts."""
    with Image.open(image_path) as img:
        rgb = np.array(img.convert("RGB"))

    height, width, _ = rgb.shape
    engine_name, seg_map, conf_map, groups = _run_segformer_inference(rgb)

    exclude_ids = groups.get("exclude", set())
    exclusion_mask = np.isin(seg_map, list(exclude_ids))
    all_building_ids = (
        groups["building"]
        | groups["roof"]
        | groups["window"]
        | groups["door"]
        | groups["pillar"]
        | groups["balcony"]
        | groups["railing"]
    )

    building_raw = np.isin(seg_map, list(all_building_ids)) & ~exclusion_mask
    building_mask = _keep_primary_building(building_raw, exclusion_mask, height * width)

    if not np.any(building_mask):
        building_mask = np.zeros((height, width), dtype=bool)
        building_mask[int(height * 0.15) : int(height * 0.90), int(width * 0.12) : int(width * 0.88)] = True

    ys, xs = np.where(building_mask)
    bbox = (int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1))
    building_width_px = bbox[2]

    ade_roof = np.isin(seg_map, list(groups["roof"])) & (np.arange(height)[:, None] < int(height * 0.65))
    ade_window = np.isin(seg_map, list(groups["window"]))
    ade_door = np.isin(seg_map, list(groups["door"]))

    roof_mask, parapets_mask = _refine_roof_and_parapets(rgb, building_mask, ade_roof, bbox)
    windows_mask, grills_mask, doors_mask = _refine_windows_grills_and_doors(
        rgb, building_mask, roof_mask, parapets_mask, ade_window, ade_door, bbox
    )
    occupied = roof_mask | parapets_mask | windows_mask | doors_mask
    pillars_mask, balconies_mask, railings_mask, gates_mask = _refine_pillars_balconies_railings_gates(
        rgb, building_mask, seg_map, groups, occupied, bbox
    )
    # Prevent compound gates from also being counted as house doors
    doors_mask = doors_mask & ~gates_mask

    non_wall = occupied | pillars_mask | balconies_mask | railings_mask | gates_mask
    walls_mask = _clean_binary_mask(building_mask & ~non_wall, kernel_size=5, min_area=180)

    masks: dict[ComponentKey, np.ndarray] = {
        "walls": walls_mask,
        "roof": roof_mask,
        "parapets": parapets_mask,
        "windows": windows_mask,
        "grills": grills_mask,
        "doors": doors_mask,
        "pillars": pillars_mask,
        "balconies": balconies_mask,
        "railings": railings_mask,
        "gates": gates_mask,
    }

    MASK_DIR.mkdir(parents=True, exist_ok=True)
    overlay_filename = f"{project_id}_overlay.png"
    _save_overlay_image(rgb, masks, MASK_DIR / overlay_filename)

    total_building_px = max(1, int(np.sum(building_mask)))
    detected_components: list[DetectedComponent] = []

    for comp_key, label, color_rgb in COMPONENT_CONFIG:
        mask = masks[comp_key]
        px_count, area_pct, instances, confidence, comp_bbox = _mask_stats(
            mask, conf_map, total_building_px
        )
        detected = px_count > 0
        mask_filename = f"{project_id}_{comp_key}.png" if detected else None
        if detected and mask_filename:
            Image.fromarray((mask.astype(np.uint8) * 255)).save(
                MASK_DIR / mask_filename,
                format="PNG",
            )

        detected_components.append(
            DetectedComponent(
                component=comp_key,
                label=label,
                detected=detected,
                enabled=detected,
                pixel_count=px_count,
                area_percentage=area_pct,
                estimated_area_sqft=0.0,
                instance_count=instances,
                confidence=confidence,
                bbox=comp_bbox,
                color_rgb=color_rgb,
                mask_filename=mask_filename,
                mask_url=f"/storage/masks/{mask_filename}" if mask_filename else None,
            )
        )

    detected_components = refresh_component_areas(
        detected_components,
        reference_width_ft=reference_width_ft,
        building_width_px=building_width_px,
        image_width_px=width,
    )

    return {
        "segmentation_engine": engine_name,
        "overlay_filename": overlay_filename,
        "building_width_px": building_width_px,
        "components": detected_components,
    }


def apply_manual_mask_edit(
    project_id: str,
    image_path: Path,
    component: ComponentKey,
    mask_png_base64: str,
    existing_components: list[DetectedComponent],
    reference_width_ft: float,
    building_width_px: int | None,
    enabled: bool = True,
) -> tuple[list[DetectedComponent], str]:
    """Update a component's binary mask from user canvas corrections and regenerate the overlay."""
    with Image.open(image_path) as img:
        rgb = np.array(img.convert("RGB"))
    height, width, _ = rgb.shape

    raw_b64 = mask_png_base64.split(",", 1)[-1]
    mask_bytes = base64.b64decode(raw_b64)
    with Image.open(BytesIO(mask_bytes)) as mask_img:
        gray_arr = np.array(mask_img.convert("L"))

    if gray_arr.shape != (height, width):
        gray_arr = cv2.resize(gray_arr, (width, height), interpolation=cv2.INTER_NEAREST)

    edited_mask = gray_arr > 127
    MASK_DIR.mkdir(parents=True, exist_ok=True)
    mask_filename = f"{project_id}_{component}.png"
    if np.any(edited_mask):
        Image.fromarray((edited_mask.astype(np.uint8) * 255)).save(
            MASK_DIR / mask_filename,
            format="PNG",
        )
    else:
        (MASK_DIR / mask_filename).unlink(missing_ok=True)

    # Load all component masks to recompute overlay and total building span
    masks: dict[ComponentKey, np.ndarray] = {}
    for comp in existing_components:
        if comp.component == component:
            masks[comp.component] = edited_mask
        elif comp.mask_filename and (MASK_DIR / comp.mask_filename).is_file():
            m = cv2.imread(str(MASK_DIR / comp.mask_filename), cv2.IMREAD_GRAYSCALE)
            if m is not None:
                if m.shape != (height, width):
                    m = cv2.resize(m, (width, height), interpolation=cv2.INTER_NEAREST)
                masks[comp.component] = m > 127
            else:
                masks[comp.component] = np.zeros((height, width), dtype=bool)
        else:
            masks[comp.component] = np.zeros((height, width), dtype=bool)

    total_building_px = max(1, int(np.sum(np.logical_or.reduce(list(masks.values())))))
    overlay_filename = f"{project_id}_overlay.png"
    _save_overlay_image(rgb, masks, MASK_DIR / overlay_filename)

    updated_list: list[DetectedComponent] = []
    for comp in existing_components:
        m = masks.get(comp.component, np.zeros((height, width), dtype=bool))
        px_count, area_pct, instances, _, comp_bbox = _mask_stats(m, None, total_building_px)
        detected = px_count > 0
        new_mask_file = f"{project_id}_{comp.component}.png" if detected else None

        if comp.component == component:
            updated_list.append(
                comp.model_copy(
                    update={
                        "detected": detected,
                        "enabled": enabled and detected,
                        "pixel_count": px_count,
                        "area_percentage": area_pct,
                        "manual_area_sqft": None,  # Reset manual area override when mask geometry changed
                        "manually_edited": True,
                        "instance_count": instances,
                        "confidence": 1.0 if detected else 0.0,
                        "bbox": comp_bbox,
                        "mask_filename": new_mask_file,
                        "mask_url": f"/storage/masks/{new_mask_file}" if new_mask_file else None,
                    }
                )
            )
        else:
            updated_list.append(
                comp.model_copy(
                    update={
                        "area_percentage": area_pct,
                    }
                )
            )

    updated_list = refresh_component_areas(
        updated_list,
        reference_width_ft=reference_width_ft,
        building_width_px=building_width_px,
        image_width_px=width,
    )
    return updated_list, overlay_filename
