from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image as RLImage,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.config import GENERATED_DIR, MASK_DIR, REPORT_DIR, UPLOAD_DIR
from app.models import Project
from app.schemas import CostEstimateSummary, PreferencesPayload
from app.services.catalog_service import get_material_spec, get_style_name


def _format_inr(amount: float) -> str:
    """Format INR cleanly with ASCII 'Rs.' for universal PDF Helvetica font compatibility."""
    return f"Rs. {amount:,.2f}"


def _scaled_rl_image(path: Path | None, max_w: float, max_h: float) -> RLImage | None:
    if not path or not path.is_file():
        return None
    with PILImage.open(path) as img:
        w, h = img.size
        buf = BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=88)
        buf.seek(0)
    scale = min(max_w / float(max(1, w)), max_h / float(max(1, h)))
    return RLImage(buf, width=w * scale, height=h * scale)


def generate_project_pdf_report(
    project: Project,
    preferences: PreferencesPayload | None,
    estimates: CostEstimateSummary | None,
) -> Path:
    """Build and persist a complete renovation summary PDF report for the project."""
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report_filename = f"{project.id}_renovation_report.pdf"
    report_path = REPORT_DIR / report_filename

    doc = SimpleDocTemplate(
        str(report_path),
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"AI House Renovation Report - {project.name}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontSize=17,
        textColor=colors.HexColor("#16324F"),
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=9,
        textColor=colors.HexColor("#5A7390"),
        spaceAfter=10,
    )
    section_style = ParagraphStyle(
        "SectionHeader",
        parent=styles["Heading2"],
        fontSize=11.5,
        textColor=colors.HexColor("#1D5A96"),
        spaceBefore=10,
        spaceAfter=5,
    )
    body_style = ParagraphStyle(
        "BodySmall",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#16324F"),
        leading=12,
    )

    story: list[object] = []

    generated_date = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    style_label = get_style_name(preferences.style_id) if preferences else "Custom Exterior"
    scope_label = preferences.renovation_scope.title() if preferences else "Moderate"

    story.append(Paragraph("AI House Renovation & Cost Estimation Report", title_style))
    story.append(
        Paragraph(
            f"Project: <b>{project.name}</b> &nbsp;|&nbsp; Style: <b>{style_label}</b> ({scope_label} Scope) "
            f"&nbsp;|&nbsp; Generated: {generated_date}",
            subtitle_style,
        )
    )

    # 1. Before, Segmentation & After images
    story.append(Paragraph("1. Original, Architectural Detection & Renovated Visualization", section_style))
    orig_path = UPLOAD_DIR / project.original_stored_filename
    overlay_path = MASK_DIR / project.segmentation_overlay_filename if project.segmentation_overlay_filename else None
    reno_path = GENERATED_DIR / project.renovated_image_filename if project.renovated_image_filename else None

    orig_rl = _scaled_rl_image(orig_path, max_w=56 * mm, max_h=45 * mm)
    overlay_rl = _scaled_rl_image(overlay_path, max_w=56 * mm, max_h=45 * mm)
    reno_rl = _scaled_rl_image(reno_path, max_w=56 * mm, max_h=45 * mm)

    img_table = Table(
        [
            [
                Paragraph("<b>Original Exterior</b>", body_style),
                Paragraph("<b>Detected Components</b>", body_style),
                Paragraph("<b>Renovated Design</b>", body_style),
            ],
            [
                orig_rl or Paragraph("Not available", body_style),
                overlay_rl or Paragraph("Not analyzed", body_style),
                reno_rl or Paragraph("Not generated", body_style),
            ],
        ],
        colWidths=[60 * mm, 60 * mm, 60 * mm],
    )
    img_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#DBE7F3")),
                ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#DBE7F3")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF6FD")),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(img_table)
    if project.generation_note:
        story.append(Spacer(1, 4))
        story.append(Paragraph(f"<i>Visualization engine note: {project.generation_note}</i>", subtitle_style))

    # 2. Selected materials, durability & coverage
    story.append(Paragraph("2. Selected Materials, Colors & Specifications", section_style))
    if preferences and preferences.components:
        mat_rows = [["Component", "Material & Category", "Color / Finish", "Durability & Maintenance"]]
        active_keys = {item.component for item in estimates.items} if estimates else set(preferences.components.keys())
        for comp_key, pref in preferences.components.items():
            if not pref.enabled or (estimates and comp_key not in active_keys):
                continue
            spec = get_material_spec(comp_key, pref.material_id)
            mat_rows.append(
                [
                    comp_key.title(),
                    Paragraph(f"<b>{spec['name']}</b><br/>{spec['category']} · {spec['coverage_description']}", body_style),
                    Paragraph(f"{pref.color_hex.upper()}<br/>{pref.finish.title()}", body_style),
                    Paragraph(f"{spec['durability']}<br/><i>{spec['maintenance']}</i>", body_style),
                ]
            )
        if len(mat_rows) > 1:
            mat_table = Table(mat_rows, colWidths=[24 * mm, 68 * mm, 26 * mm, 62 * mm])
            mat_table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2570B8")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("FONTSIZE", (0, 0), (-1, -1), 8),
                        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#DBE7F3")),
                        ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#DBE7F3")),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F7FBFF")]),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ]
                )
            )
            story.append(mat_table)
    else:
        story.append(Paragraph("No custom component materials saved yet.", body_style))

    story.append(Spacer(1, 6))

    # 3. Area, quantities & itemized INR cost table
    story.append(Paragraph("3. Surface Measurements, Material Quantities & Itemized Costs (INR)", section_style))
    if estimates and estimates.items:
        est_rows = [["Component", "Area (sq.ft)", "Qty (incl. Wastage)", "Mat Rate", "Lab Rate", "Material", "Labor", "Total"]]
        for item in estimates.items:
            approx_tag = " (Approx.)" if item.is_approximate else " (Manual)"
            qty_str = f"{item.quantity:,.1f} {item.unit}"
            if item.tile_count:
                qty_str += f"\n(~{item.tile_count:,} tiles)"
            est_rows.append(
                [
                    Paragraph(f"<b>{item.label}</b><br/><i>{item.measurement_note}</i>", body_style),
                    f"{item.area_sqft:,.1f}{approx_tag}",
                    qty_str,
                    _format_inr(item.material_rate_inr),
                    _format_inr(item.labor_rate_inr),
                    _format_inr(item.material_cost_inr),
                    _format_inr(item.labor_cost_inr),
                    _format_inr(item.total_cost_inr),
                ]
            )
        est_rows.append(["", "", "", "", "", "Material Subtotal", "", _format_inr(estimates.material_subtotal_inr)])
        est_rows.append(["", "", "", "", "", "Labor Subtotal", "", _format_inr(estimates.labor_subtotal_inr)])
        est_rows.append(["", "", "", "", "", "Scaffolding & Prep (5%)", "", _format_inr(estimates.scaffolding_prep_inr)])
        est_rows.append(["", "", "", "", "", "GST (18%)", "", _format_inr(estimates.gst_inr)])
        est_rows.append(["", "", "", "", "", "Grand Total Estimate", "", _format_inr(estimates.grand_total_inr)])

        est_table = Table(
            est_rows,
            colWidths=[34 * mm, 21 * mm, 25 * mm, 19 * mm, 18 * mm, 21 * mm, 20 * mm, 22 * mm],
        )
        summary_start = len(est_rows) - 5
        est_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2570B8")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                    ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                    ("ALIGN", (0, 0), (0, -1), "LEFT"),
                    ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#DBE7F3")),
                    ("INNERGRID", (0, 0), (-1, summary_start - 1), 0.4, colors.HexColor("#DBE7F3")),
                    ("LINEABOVE", (0, summary_start), (-1, summary_start), 0.8, colors.HexColor("#9EC7EE")),
                    ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                    ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#EEF6FD")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(est_table)
        story.append(Spacer(1, 6))
        story.append(
            Paragraph(
                f"Calibration reference facade width: <b>{estimates.reference_width_ft:.1f} ft</b> &nbsp;|&nbsp; "
                f"Total renovated area: <b>{estimates.total_area_sqft:,.1f} sq. ft.</b>",
                body_style,
            )
        )
    else:
        story.append(Paragraph("Cost estimate has not been calculated yet.", body_style))

    story.append(Spacer(1, 8))
    story.append(
        Paragraph(
            "<i>Note: Automatic measurements marked '(Approx.)' are estimated from 2D exterior elevation segmentation "
            "and user-calibrated facade width. On-site contractor verification is recommended prior to material procurement.</i>",
            subtitle_style,
        )
    )

    doc.build(story)
    return report_path
