# AI-Based Exterior House Renovation & Cost Estimation System

A full-stack 8-step guided web application for uploading exterior house photographs, segmenting architectural components with Computer Vision, generating realistic exterior renovations (Google Gemini image-to-image + local mask-guided architectural CV synthesizer), calibrating surface areas and material quantities, estimating component-wise costs in INR (₹), managing saved projects, and downloading PDF renovation reports.

---

## 1. System Architecture & 8-Step Workflow

```text
React + Vite Frontend (8-Step Guided Wizard + My Projects Drawer)
        │  REST / JSON + Multipart FormData + Static Media
        ▼
FastAPI Backend (/api/v1/*)
 ├── upload_service.py       → Streaming 10 MB limit + Pillow image validation
 ├── segmentation_service.py → SegFormer ADE20K + OpenCV 10-component masks + manual edits
 ├── catalog_service.py      → 3 scopes, 5 styles, rich INR material & labor catalog
 ├── generation_service.py   → Mask-guided Google Gemini image edit + local 3D CV synthesizer
 ├── estimation_service.py   → Scale calibration, wastage, tile/paint/pillar/railing math, INR rates
 ├── report_service.py       → ReportLab A4 PDF generator (images + specs + itemized INR table)
 └── SQLite (renovation.db)  → Persisted Project state, variants, rate overrides & file links
```

### User Workflow
1. **Upload Photo**: Drag-and-drop or browse JPG/JPEG/PNG/WEBP (max 10 MB), name project, and enter approximate facade width (ft).
2. **AI Analysis**: SegFormer ADE20K + OpenCV segments **Exterior Walls, Roof & Overhangs, Parapets & Cornices, Windows, Window Grills, Doors & Main Entry, Pillars & Columns, Balconies & Slabs, Balcony Railings, and Compound Gates**. Users can toggle components, calibrate facade width, or manually paint/box/erase masks in the interactive canvas editor.
3. **Style & Materials**: Choose renovation scope (*Light*, *Moderate*, *Extensive*), architectural style preset, and per-component materials, textures, finishes, and colors (with durability, coverage, and maintenance metadata).
4. **Visualization**: Generates renovated exteriors via Google Gemini image-to-image (sending both the house photo and segmentation overlay) or the local mask-guided 3D architectural CV synthesizer. Supports multiple saved design combinations (*Variants*).
5. **Review & Adjust**: Interactive drag-slider and side-by-side Before & After comparator with variant switching and scale recalibration.
6. **Area & Quantities**: Approximate vs. user-adjusted surface areas (sq.ft), wastage allowances, paint liters, tile counts based on tile dimensions, and running-foot spans.
7. **Cost Estimate (INR ₹)**: Separate material and labor rates (live-editable by the user), 5% scaffolding/surface prep, 18% GST, and Grand Total in Indian Rupees.
8. **Renovation Report**: One-click downloadable PDF report containing original, segmentation overlay, and renovated images, material specifications, measurements, quantities, and itemized INR costs.

---

## 2. Technologies & AI Models Used

- **Frontend**: React 19, Vite 8, Oxlint, native HTML5 Canvas & Pointer Events (no external UI bloat).
- **Backend**: FastAPI, Uvicorn, SQLAlchemy 2, SQLite, ReportLab, HTTPX, Pillow, NumPy, OpenCV (`opencv-python-headless`), PyTorch (CPU), Hugging Face Transformers.
- **Computer Vision Model**: `nvidia/segformer-b0-finetuned-ade-512-512` (ADE20K semantic segmentation running locally on CPU) combined with OpenCV morphological/edge/contour post-processing (plus an automatic OpenCV structural fallback if model weights are unavailable offline).
- **AI Image-to-Image Generation**:
  - Primary: Google Gemini multimodal image editing (`gemini-2.5-flash-image` with fallback to `gemini-3.1-flash-image` / `gemini-3.1-flash-lite-image` via `GEMINI_API_KEY` / `GOOGLE_API_KEY` in `backend/.env`).
  - Fallback / Fast Local Mode: Mask-guided LAB lighting-preserving synthesis with procedural 3D heightmap bump shading (stone, brick, wood HPL, fluted stone, standing-seam/clay roof tiles) and synthesized architectural railings, window grills, pillar capitals/plinths, parapet coping, and compound gates.

---

## 3. Area, Quantity & Cost Methodology

1. **2D-to-Real-World Scale Calibration**:
   - Using detected building width in pixels (`building_width_px`) and user-provided `reference_width_ft`:
     - `ft_per_px = reference_width_ft / building_width_px`
     - `sq_ft_per_px = ft_per_px²`
2. **Component Surface Area**:
   - Standard planar components (walls, roof, parapets, windows, grills, doors, balconies, railings, gates): `area_sqft = pixel_count × sq_ft_per_px`.
   - **Pillars & Columns**: Applies a `2.5×` 3D wrap multiplier to convert 2D elevation width into approximate perimeter surface area.
   - **Linear Elements** (railings, parapets, gates, balconies): Also reports approximate running span (`linear_length_ft = bbox_width_px × ft_per_px`).
   - Automatic measurements are explicitly flagged **`Approx.`**; user-entered values are flagged **`Manual`**.
3. **Material Quantities & Wastage**:
   - `effective_area = area_sqft × (1 + wastage_pct / 100)`
   - **Paint**: `ceil(effective_area / sqft_per_litre)` (Liters, 2 coats + primer).
   - **Tiles / Stone / Bricks / Panels**: Reports both `effective_area` (Sq. Ft.) and `tile_count = ceil(effective_area / tile_size_sqft)`.
4. **INR Cost Breakdown**:
   - `material_cost = effective_area × material_rate_inr`
   - `labor_cost = area_sqft × labor_rate_inr`
   - `scaffolding_prep = 5% × (material_subtotal + labor_subtotal)`
   - `gst = 18% × (material_subtotal + labor_subtotal + scaffolding_prep)`
   - `grand_total = material_subtotal + labor_subtotal + scaffolding_prep + gst`

---

## 4. Assumptions & Limitations (48-Hour Prototype Scope)

- **2D Elevation Approximation**: A single front-facing photograph cannot directly measure recessed side returns, depth, or roof pitch angle; users should calibrate facade width and override critical component areas in Step 6 before procurement.
- **CPU-Only Hardware & Free-Tier Quota**: The local machine has no CUDA GPU (`torch` CPU only). Local diffusion models (SDXL/ControlNet) are intentionally omitted in favor of Google Gemini free-tier image-to-image + the local mask-guided 3D CV synthesizer, which serves as an immediate fallback whenever free-tier Gemini API rate/token quotas (`HTTP 429`) are reached.
- **No Multi-User Authentication**: Projects are persisted locally in SQLite (`backend/storage/renovation.db`) for single-workspace use.

---

## 5. Running & Testing Locally

### Backend
```powershell
cd "d:\Codes\AI House Renovation\backend"
.\venv\Scripts\uvicorn.exe app.main:app --reload
```
API docs: `http://127.0.0.1:8000/docs`

Run backend automated tests:
```powershell
cd "d:\Codes\AI House Renovation\backend"
.\venv\Scripts\python.exe -m pytest -v
```

### Frontend
```powershell
cd "d:\Codes\AI House Renovation\frontend"
npm run dev
```
Open `http://localhost:5173` in your browser.

Verify frontend lint & production build:
```powershell
cd "d:\Codes\AI House Renovation\frontend"
npm run lint
npm run build
```
