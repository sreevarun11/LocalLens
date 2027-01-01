import io
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from xml.sax.saxutils import escape as xml_escape

import segno
from reportlab.graphics.shapes import Drawing, Rect
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from backend.app.config import resolve_project_path

# ==============================================================================
# Page Geometry & Cartographic Editorial Palette
# ==============================================================================
PAGE_WIDTH, PAGE_HEIGHT = letter  # 612.0 x 792.0 pt
MARGIN_X = 40.0
CONTENT_W = PAGE_WIDTH - (2 * MARGIN_X)  # 532.0 pt exact usable width

C_INK = colors.HexColor("#20252B")
C_SLATE = colors.HexColor("#505A62")
C_ALABASTER = colors.HexColor("#F7F6F2")
C_WHITE = colors.white
C_STONE = colors.HexColor("#DDDCD6")
C_NAVY = colors.HexColor("#233B50")
C_BRONZE = colors.HexColor("#B49B78")

FONT_DIR = resolve_project_path("backend/app/assets/fonts")
_FONTS_INITIALIZED = False
_SUPPORTED_CMAPS: dict[str, set[int]] = {}


def _ensure_fonts_registered() -> None:
    """
    Registers bundled Noto Serif, Noto Sans, and Noto Sans Mono TTF fonts
    and verifies the Indian Rupee glyph (U+20B9) is present.
    """
    global _FONTS_INITIALIZED
    if _FONTS_INITIALIZED:
        return

    font_files = {
        "NotoSans": "NotoSans-Regular.ttf",
        "NotoSans-Bold": "NotoSans-Bold.ttf",
        "NotoSans-Italic": "NotoSans-Italic.ttf",
        "NotoSans-BoldItalic": "NotoSans-BoldItalic.ttf",
        "NotoSerif": "NotoSerif-Regular.ttf",
        "NotoSerif-Bold": "NotoSerif-Bold.ttf",
        "NotoSansMono": "NotoSansMono-Regular.ttf",
        "NotoSansMono-Bold": "NotoSansMono-Bold.ttf",
    }

    for font_name, filename in font_files.items():
        path = os.path.join(FONT_DIR, filename)
        if not os.path.exists(path):
            raise FileNotFoundError(f"Required bundled PDF font not found: {path}")
        ttf = TTFont(font_name, path)
        _SUPPORTED_CMAPS[font_name] = set(ttf.face.charToGlyph.keys())
        pdfmetrics.registerFont(ttf)

    registerFontFamily(
        "NotoSans",
        normal="NotoSans",
        bold="NotoSans-Bold",
        italic="NotoSans-Italic",
        boldItalic="NotoSans-BoldItalic",
    )
    registerFontFamily(
        "NotoSerif",
        normal="NotoSerif",
        bold="NotoSerif-Bold",
        italic="NotoSerif",
        boldItalic="NotoSerif-Bold",
    )
    registerFontFamily(
        "NotoSansMono",
        normal="NotoSansMono",
        bold="NotoSansMono-Bold",
        italic="NotoSansMono",
        boldItalic="NotoSansMono-Bold",
    )

    if 0x20B9 not in _SUPPORTED_CMAPS.get("NotoSans", set()):
        raise RuntimeError("Bundled NotoSans font is missing the Indian Rupee glyph (U+20B9).")

    _FONTS_INITIALIZED = True


def _clean_text(value: Any, font_name: str = "NotoSans") -> str:
    """
    XML-escapes text and replaces glyphs missing from NotoSans (such as <= / >= math
    symbols) with NotoSansMono inline spans or safe ASCII equivalents to prevent tofu boxes.
    """
    if value is None:
        return ""
    raw = str(value)
    # Strip control characters except tab/newline
    raw = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", raw)

    supported_sans = _SUPPORTED_CMAPS.get(font_name, set())
    supported_mono = _SUPPORTED_CMAPS.get("NotoSansMono", set())

    out_parts: list[str] = []
    for ch in raw:
        cp = ord(ch)
        if ch == "\n":
            out_parts.append("<br/>")
        elif cp in supported_sans or cp < 128:
            out_parts.append(xml_escape(ch))
        elif cp in supported_mono and font_name != "NotoSansMono":
            out_parts.append(f"<font name='NotoSansMono'>{xml_escape(ch)}</font>")
        elif ch == "\u2610":  # BALLOT BOX fallback
            out_parts.append("[ ]")
        else:
            # Skip unmapped pictographs/tofu triggers safely
            out_parts.append("")
    return "".join(out_parts)


def _plain_canvas_text(value: Any, max_len: int = 80) -> str:
    """Sanitizes text for direct canvas drawString calls (header/footer)."""
    raw = re.sub(r"[\x00-\x1f\x7f]", " ", str(value or "")).strip()
    supported = _SUPPORTED_CMAPS.get("NotoSans", set())
    cleaned = "".join(ch for ch in raw if ord(ch) in supported or ord(ch) < 128)
    if len(cleaned) > max_len:
        return cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


IST = timezone(timedelta(hours=5, minutes=30))


def _indian_date(value: str | datetime | None, with_time: bool = False) -> str:
    if not value:
        return "Date unavailable"
    try:
        dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return "Date unavailable"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).strftime("%d %b %Y, %I:%M %p IST" if with_time else "%d %B %Y")


def _aqi_label(value) -> str:
    if value is None or value < 0:
        return "Unavailable"
    # US EPA AirNow AQI bands. Do not apply them to another scale.
    for upper, label in ((50, "Good"), (100, "Moderate"), (150, "Unhealthy for sensitive groups"),
                         (200, "Unhealthy"), (300, "Very unhealthy")):
        if value <= upper:
            return f"{label} (US AQI {value})"
    return f"Hazardous (US AQI {value})"


def _water_classification(data: dict, *, comparison=False) -> str:
    category = data.get("assessment_category")
    if not category:
        return "Groundwater extraction classification unavailable."
    year = data.get("category_year") or "year unavailable"
    region = (f"{data['mandal_name']} mandal" if data.get("mandal_name")
              else f"{data['district_name']} district" if data.get("district_name") else "area")
    baseline = data.get("district_year")
    extra = f" District baseline {baseline}." if baseline and baseline != data.get("category_year") else ""
    if comparison:
        return f"{category} extraction category ({region}, {year}).{extra}"
    return f"Groundwater extraction in {region} was classified as “{category}” ({year}).{extra}"


def _compact_name(value: str) -> str:
    # Old display labels may have had an entire reverse-geocoded address appended.
    first = value.split(",", 1)[0].strip()
    return _plain_canvas_text(first or value, max_len=60)



def _checkbox_drawing() -> Drawing:
    """Draws a crisp printable 9.5 x 9.5 pt physical verification checkbox square."""
    d = Drawing(12.0, 11.0)
    d.add(Rect(0.5, 1.0, 9.0, 9.0, rx=1.2, ry=1.2, fillColor=C_WHITE, strokeColor=C_SLATE, strokeWidth=0.8))
    return d


class NumberedCanvas(canvas.Canvas):
    """
    Two-pass canvas drawing Cartographic Editorial running headers (Page 2+)
    and 532 pt aligned footers with Page X of Y on every page.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            # Annotation identifiers are document-wide, including links added
            # during this second pass. Never rewind them with the page state.
            state.pop("_annotationCount", None)
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count: int):
        _ensure_fonts_registered()
        self.saveState()

        short_id = getattr(self, "report_id_str", "")
        locality_label = _plain_canvas_text(getattr(self, "locality_label_str", ""), max_len=64)

        # Running Header on Page 2+
        if self._pageNumber > 1:
            header_y = PAGE_HEIGHT - 26.0
            self.setFont("NotoSans-Bold", 7.2)
            self.setFillColor(C_NAVY)
            self.drawString(MARGIN_X, header_y, "LocalLens")
            title_offset = pdfmetrics.stringWidth("LocalLens", "NotoSans-Bold", 7.2)
            self.setFont("NotoSans", 7.2)
            self.setFillColor(C_SLATE)
            if locality_label:
                self.drawString(MARGIN_X + title_offset, header_y, f"  ·  {locality_label}")
            self.setFont("NotoSansMono", 7.0)
            self.drawRightString(PAGE_WIDTH - MARGIN_X, header_y, f"ID {short_id}")

            self.setStrokeColor(C_STONE)
            self.setLineWidth(0.5)
            self.line(MARGIN_X, PAGE_HEIGHT - 32.0, PAGE_WIDTH - MARGIN_X, PAGE_HEIGHT - 32.0)

        # Reserve this space in the document frame. A verification block can
        # never create a page of its own or obscure the last checklist item.
        self.setStrokeColor(C_BRONZE)
        self.setLineWidth(0.8)
        self.line(MARGIN_X, 93, PAGE_WIDTH - MARGIN_X, 93)
        self.setFillColor(C_NAVY)
        self.setFont("NotoSans-Bold", 8)
        self.drawString(MARGIN_X, 78, "SOURCES AND VERIFICATION")
        self.setFont("NotoSansMono", 7.5)
        self.drawRightString(PAGE_WIDTH - MARGIN_X - 72, 78, f"ID {short_id}   /   {self._pageNumber} of {page_count}")
        footer = self.source_paragraph
        _, height = footer.wrap(CONTENT_W - 73, 66)
        footer.drawOn(self, MARGIN_X, 72 - height)
        qr_x = PAGE_WIDTH - MARGIN_X - 62
        self.drawImage(self.qr_image, qr_x, 23, 62, 62, preserveAspectRatio=True)
        self.linkURL(self.record_url, (qr_x, 23, qr_x + 62, 85), relative=0)
        self.setFont("NotoSans-Bold", 7)
        self.drawCentredString(qr_x + 31, 16, "Verify record")

        self.restoreState()


def generate_report_pdf(
    output_path: str,
    report_id: str,
    locality_name: str,
    verification_hash: str,
    verification_url: str,
    findings: list[dict[str, Any]],
    amenity_rows: list[dict[str, Any]],
    env_data: dict[str, Any] | None,
    water_data: dict[str, Any] | None = None,
    safety_data: dict[str, Any] | None = None,
    property_context: dict[str, Any] | None = None,
    checklist_questions: list[str] | None = None,
    comparison_name: str | None = None,
    user_profile: str = "family",
    user_priorities: list[str] | None = None,
    gaps: list[dict[str, Any]] | None = None,
    coords: dict[str, float] | None = None,
    resolved_locality_name: str | None = None,
    radius_m: int = 1500,
    sections_included: list[str] | None = None,
    comparison_data: dict[str, Any] | None = None,
    created_at: str | datetime | None = None,
    map_extract_date: str | None = None,
    postal_context: dict[str, Any] | None = None,
) -> str:
    """Render the selected evidence. Full measurements and digests stay in the private snapshot."""
    _ensure_fonts_registered()
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)

    doc = SimpleDocTemplate(
        output_path,
        pagesize=letter,
        # The default ReportLab frame adds 6 pt of internal padding on each edge.
        leftMargin=MARGIN_X - 6,
        rightMargin=MARGIN_X - 6,
        topMargin=36,
        bottomMargin=98,
    )

    def style(name, size, leading, font="NotoSans", colour=C_INK, **kwargs):
        return ParagraphStyle(name, fontName=font, fontSize=size, leading=leading, textColor=colour, **kwargs)

    body_style = style("Text", 9.6, 13.2)
    body_bold = style("Strong", 9.6, 13.2, "NotoSans-Bold", C_NAVY)
    caption_style = style("Caption", 8.3, 11.3, colour=C_SLATE)
    italic_note_style = style("Note", 8.5, 11.5, "NotoSans-Italic", C_SLATE)
    th_style = style("Column", 8.4, 11.2, "NotoSans-Bold", C_NAVY)
    section_style = style("Section", 12.2, 16, "NotoSerif-Bold", C_NAVY)
    title_style = style("Title", 23, 29, "NotoSerif-Bold", C_INK)
    date_style = style("Date", 9, 13, "NotoSans-Bold", C_NAVY, alignment=2)

    def _section_header_flowables(title: str, subtitle: str | None = None) -> list[Any]:
        out = [Spacer(1, 7), Paragraph(_clean_text(title, "NotoSerif-Bold"), section_style), Spacer(1, 5)]
        if subtitle:
            out.extend([Paragraph(_clean_text(subtitle), caption_style), Spacer(1, 3)])
        return out

    primary = (postal_context or {}).get("primary") or {}
    display_name = _compact_name(resolved_locality_name or locality_name)
    if primary:
        display_name = f"{_compact_name(primary['name'])} · {primary['postal_code']}"
    generated_str = _indian_date(created_at or datetime.now(timezone.utc))
    profile = user_profile.replace("_", " ").title()
    radius = f"{radius_m / 1000:g} km" if radius_m >= 1000 else f"{radius_m} m"
    masthead = Table([[
        Paragraph("<b>LocalLens</b> &nbsp; / &nbsp; NEIGHBOURHOOD REPORT", body_bold),
        Paragraph(_clean_text(generated_str), date_style),
    ]], colWidths=[365, CONTENT_W - 365])
    masthead.setStyle(TableStyle([
        ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    details = [primary.get("district"), primary.get("state"), f"{radius} radius", f"{profile} profile"]
    story = [masthead, Spacer(1, 7), Paragraph(_clean_text(display_name, "NotoSerif-Bold"), title_style),
             Spacer(1, 3), Paragraph(_clean_text("   ·   ".join(d for d in details if d)), body_style)]
    if primary:
        story.append(Paragraph("Approximate postal centre. Distances from your property may differ.", caption_style))
    story.append(HRFlowable(width=CONTENT_W, thickness=1.2, color=C_BRONZE, spaceBefore=9, spaceAfter=3))


    # Active sections normalization (backwards-compatible when sections_included is None)
    active_sections = (
        set(sections_included)
        if sections_included is not None
        else {"summary", "amenities", "environment", "checklist", "sources"}
    )

    # Extract nearest entity landmark names from findings / safety_data as fallback when
    # older snapshots did not store nearest_name directly in amenity_rows
    landmark_fallback_by_cat: dict[str, tuple[str, int | None]] = {}
    for f in findings or []:
        prio = f.get("priority")
        ents = f.get("entities") or []
        if prio and ents and isinstance(ents[0], dict) and ents[0].get("name"):
            landmark_fallback_by_cat[prio] = (str(ents[0]["name"]), ents[0].get("distance_m"))
    if safety_data and safety_data.get("nearby_facilities"):
        first_sf = safety_data["nearby_facilities"][0]
        if isinstance(first_sf, dict) and first_sf.get("name"):
            landmark_fallback_by_cat["safety_infrastructure"] = (
                str(first_sf["name"]),
                first_sf.get("distance_m"),
            )


    labels = {
        "healthcare": "Health care", "education": "Schools and education",
        "safety_infrastructure": "Emergency services", "daily_life": "Daily essentials",
        "transport": "Transport", "lifestyle": "Dining and recreation",
    }

    def label(key):
        return labels.get(key, (key or "").replace("_", " ").title())

    if "summary" in active_sections and amenity_rows:
        mapped, missing, unavailable = [], [], []
        for row in amenity_rows:
            count = row.get("count")
            if count is None or row.get("status") in ("error", "unavailable"):
                group = unavailable
            else:
                group = mapped if count else missing
            group.append(label(row.get("category")).lower())

        def join_names(items):
            return ", ".join(items[:-1]) + " and " + items[-1] if len(items) > 1 else items[0]

        sentences = []
        if mapped:
            sentences.append(f"Within {radius}, the map shows {join_names(mapped)}.")
        if missing:
            sentences.append(f"No listings were mapped for {join_names(missing)} in this area.")
        if unavailable:
            sentences.append(f"We could not check {join_names(unavailable)}.")
        story.append(KeepTogether([
            *_section_header_flowables("Neighbourhood at a glance"),
            Paragraph(_clean_text(" ".join(sentences)), body_style), Spacer(1, 4),
        ]))

    if "amenities" in active_sections:
        amenity_table_data = [[Paragraph(name, th_style) for name in
                               ("Category", "Mapped", "Distance", "Nearest place or availability")]]
        if not amenity_rows:
            amenity_table_data.append([Paragraph("Nearby places", body_style), "Unavailable", "—", ""])
        else:
            for row in amenity_rows:
                cat_key = row.get("category", "")
                cat_label = label(cat_key)
                count_val = row.get("count")
                nearest_m = row.get("nearest_m")
                nearest_name = row.get("nearest_name")
                row_status = row.get("status", "available")

                if not nearest_name and cat_key in landmark_fallback_by_cat:
                    fb_name, fb_dist = landmark_fallback_by_cat[cat_key]
                    nearest_name = fb_name
                    if nearest_m is None:
                        nearest_m = fb_dist

                if row_status in ("error", "unavailable") or count_val is None:
                    count, distance = "Unavailable", "—"
                    note = "Lookup failed" if row_status == "error" else "No coverage information"
                elif count_val == 0:
                    count, distance, note = "0", "—", "No listing in this radius"
                else:
                    count = f"{'At least ' if row.get('lower_bound') else ''}{count_val}"
                    distance = f"{nearest_m} m" if nearest_m is not None else "Unknown"
                    note = str(nearest_name or "Name unavailable")
                amenity_table_data.append([
                    Paragraph(_clean_text(cat_label), body_style),
                    Paragraph(_clean_text(count), body_bold if count_val else body_style),
                    Paragraph(_clean_text(distance), body_style),
                    Paragraph(_clean_text(note), body_style),
                ])

        t_amenities = Table(
            amenity_table_data,
            colWidths=[131.0, 82.0, 67.0, 252.0],
            repeatRows=1,
        )
        amenity_style_cmds = [
            ("BACKGROUND", (0, 0), (-1, 0), C_ALABASTER),
            ("BOX", (0, 0), (-1, -1), 0.5, C_STONE),
            ("LINEBELOW", (0, 0), (-1, -1), 0.5, C_STONE),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ]
        for idx in range(2, len(amenity_table_data), 2):
            amenity_style_cmds.append(("BACKGROUND", (0, idx), (-1, idx), C_ALABASTER))
        t_amenities.setStyle(TableStyle(amenity_style_cmds))

        story.append(
            KeepTogether([
                *_section_header_flowables("Nearby everyday essentials"),
                t_amenities,
                Spacer(1, 4),
                Paragraph("Straight-line distances. Routes can be longer. Zero means no mapped listing, and coverage may be incomplete."
                          + (" ‘At least’ means the search reached its result limit."
                             if any(row.get("lower_bound") for row in amenity_rows or []) else ""), caption_style),
                Spacer(1, 5),
            ])
        )

    if "summary" in active_sections:
        for finding in findings or []:
            if finding.get("priority") == "commute":
                route = (finding.get("detail") if finding.get("metric_value") is not None
                         else "No travel time available. Check the route at your usual travel time.")
                story.append(KeepTogether([
                    *_section_header_flowables("Your commute"),
                    Paragraph(_clean_text(route or finding.get("headline")), body_style), Spacer(1, 5),
                ]))

    if "environment" in active_sections:
        air, water = env_data or {}, water_data or {}
        lines = []
        category = water.get("assessment_category") or ""
        message = _water_classification(water)
        if any(word in category.lower() for word in ("over", "critical")):
            message += " Ask about summer shortages and tanker costs."
        message += " This assessment does not establish drinking water quality."
        lines.append(("Water", message))
        readings = []
        if air.get("aqi") is not None:
            readings.append(_aqi_label(air["aqi"]) if air.get("aqi_scale", "US AQI") == "US AQI"
                            else f"{air['aqi_scale']} {air['aqi']}")
        else:
            readings.append("Air quality unavailable")
        if air.get("temperature_c") is not None:
            readings.append(f"{air['temperature_c']:g}°C")
        if air.get("weather_desc"):
            readings.append(str(air["weather_desc"]))
        if air:
            grid = air.get("model_grid_resolution_km")
            readings.append(f"Regional estimate ({grid:g} km grid)" if grid else "Regional estimate")
            if air.get("measured_at"):
                readings.append(_indian_date(air["measured_at"], with_time=True).replace(" ", "\u00a0"))
        else:
            readings.append("Weather unavailable")
        lines.append(("Air and weather", " · ".join(readings)))
        stations = (safety_data or {}).get("nearby_facilities") or []
        services = []
        for kind, name in (("police", "Police"), ("fire_station", "Fire")):
            distances = [f["distance_m"] for f in stations
                         if f.get("facility_type") == kind and f.get("distance_m") is not None]
            if distances:
                services.append(f"{name} {min(distances)} m")
        safety = (" · ".join(services) + ". " if services else "")
        safety += "Local crime figures are unavailable. Nearby services cannot establish safety."
        lines.append(("Public safety", safety))
        context_table = Table([[Paragraph(title, body_bold), Paragraph(_clean_text(value), body_style)]
                               for title, value in lines], colWidths=[102, CONTENT_W - 102])
        context_table.setStyle(TableStyle([
            ("LINEABOVE", (0, 0), (-1, -1), 0.5, C_STONE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(KeepTogether([*_section_header_flowables("Water, air and public safety"),
                                   context_table, Spacer(1, 4)]))

    if "summary" in active_sections:
        notes = []
        for finding in findings or []:
            priority = finding.get("priority")
            if priority == "commute":
                continue
            if "environment" in active_sections and finding.get("metric_name") in ("aqi", "assessment_category"):
                continue
            note = finding.get("preference_note")
            if note:
                headline = label(priority)
            elif (finding.get("metric_name", "").startswith("nearest_") and "amenities" in active_sections
                  and any(row.get("category") == priority for row in amenity_rows or [])):
                continue  # Already in the table. Keep findings with individual distance limits.
            else:
                headline = finding.get("headline") or label(priority)
                note = finding.get("detail")
            notes.append(Paragraph(f"<b>{_clean_text(headline)}</b>   {_clean_text(note or '')}", body_style))
        if notes:
            story.append(KeepTogether([*_section_header_flowables("What matters to you"), notes[0]]))
            story.extend(notes[1:])
            story.append(Spacer(1, 5))

    supplied_property_fields: dict[str, str] = {}
    if property_context:
        for k, v in property_context.items():
            if v is not None and str(v).strip() and str(v).strip().lower() not in (
                "none",
                "null",
                "n/a",
                "not provided",
            ):
                supplied_property_fields[k] = str(v).strip()

    has_property_context = len(supplied_property_fields) > 0
    has_comparison = bool(comparison_name and comparison_name.strip())
    has_checklist = bool(checklist_questions and len(checklist_questions) > 0) and ("checklist" in active_sections)
    if has_property_context:
        prop_label_map = {
            "property_address": "Specific Address / Project Name",
            "floor_level": "Floor Level",
            "unit_facing": "Unit Facing Orientation",
            "water_source_declared": "Declared Water Source",
            "power_backup_declared": "Declared Power Backup",
            "rent_or_price": "Quoted Rent / Price",
            "user_notes": "Requester Notes & Inquiries",
        }
        prop_rows = [[Paragraph("Declared Property Attribute", th_style), Paragraph("User-Supplied Detail", th_style)]]
        for field_key, field_label in prop_label_map.items():
            if field_key in supplied_property_fields:
                val = supplied_property_fields[field_key]
                if field_key == "rent_or_price" and not val.startswith("Rs.") and not val.startswith("\u20b9"):
                    val = f"\u20b9 {val}"
                prop_rows.append([
                    Paragraph(_clean_text(field_label), body_style),
                    Paragraph(_clean_text(val), body_bold),
                ])

        t_prop = Table(prop_rows, colWidths=[176.0, 356.0], repeatRows=1)  # = 532.0 pt
        prop_styles = [
            ("BACKGROUND", (0, 0), (-1, 0), C_ALABASTER),
            ("BOX", (0, 0), (-1, -1), 0.5, C_STONE),
            ("LINEBELOW", (0, 0), (-1, -1), 0.5, C_STONE),
            ("LINEAFTER", (0, 0), (0, -1), 0.5, C_STONE),
            ("TOPPADDING", (0, 0), (-1, -1), 2.0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2.0),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]
        for idx in range(2, len(prop_rows), 2):
            prop_styles.append(("BACKGROUND", (0, idx), (-1, idx), C_ALABASTER))
        t_prop.setStyle(TableStyle(prop_styles))

        story.append(
            KeepTogether([
                *_section_header_flowables("Property details you supplied"),
                t_prop,
                Spacer(1, 1.5),
                Paragraph(
                    "You supplied these details. LocalLens has not inspected the property or verified these statements.",
                    italic_note_style,
                ),
                Spacer(1, 4),
            ])
        )

    # --- REAL LOCALITY COMPARISON ---
    if has_comparison:
        comp_display = comparison_name.strip() if comparison_name else ""
        primary_counts = {r.get("category", ""): r.get("count") for r in (amenity_rows or []) if r.get("category")}
        primary_bounds = {row["category"]: row["count"] for row in amenity_rows or []
                          if row.get("category") and row.get("lower_bound") and row.get("count")}
        for category in primary_bounds:
            primary_counts[category] = None
        primary_nearest = {r.get("category", ""): r.get("nearest_m") for r in (amenity_rows or []) if r.get("category")}
        has_real_comp = comparison_data is not None
        comp_counts = (comparison_data.get("counts_by_category") or {}) if has_real_comp else {}
        comp_nearest = (comparison_data.get("nearest_by_category") or {}) if has_real_comp else {}

        def _fmt_cat(cnt: Any, near_m: Any, lower_bound: int | None) -> str:
            if lower_bound:
                return f"At least {lower_bound}" + (f" ({near_m} m)" if near_m is not None else "")
            if cnt is None:
                return "Unavailable"
            if int(cnt) == 0:
                return "0 mapped"
            if near_m is not None:
                return f"{cnt} ({near_m} m)"
            return f"{cnt} found"

        comparable = (comparison_data or {}).get("comparable", {})

        def _diff_int(a: int | None, b: int | None, key: str) -> str:
            if a is None or b is None:
                return "Comparison unavailable" if not has_real_comp else "Unavailable"
            if comparison_data and comparison_data.get("same_map_source") is False:
                return "Different map sources"
            if comparable.get(key) is False:
                return "Cannot compare"
            delta = a - b
            if delta == 0:
                return "Equal"
            return f"{abs(delta)} more in {locality_name if delta > 0 else comp_display}"

        comp_rows = [
            [
                Paragraph("Metric / Category", th_style),
                Paragraph(_clean_text(display_name), th_style),
                Paragraph(_clean_text(_compact_name(comp_display)), th_style),
                Paragraph("Difference", th_style),
            ]
        ]

        # Overlapping categories should never be added up as distinct facilities.
        for ck in primary_counts:
            clabel = label(ck)
            p_cnt = primary_counts.get(ck)
            p_near = primary_nearest.get(ck)
            c_cnt = comp_counts.get(ck) if has_real_comp else None
            c_near = comp_nearest.get(ck) if has_real_comp else None
            if has_real_comp and ck == "safety_infrastructure" and c_cnt is None:
                c_cnt = comparison_data.get("safety_facilities_count")
                c_near = comparison_data.get("nearest_safety_m")
            elif has_real_comp and c_near is None:
                c_near = comparison_data.get(f"nearest_{ck}_m")

            comp_rows.append([
                Paragraph(clabel, body_style),
                Paragraph(_clean_text(_fmt_cat(p_cnt, p_near, primary_bounds.get(ck))), body_style),
                Paragraph(_clean_text(_fmt_cat(c_cnt, c_near, (comparison_data or {}).get("lower_bounds", {}).get(ck))), body_style),
                Paragraph(_clean_text(_diff_int(p_cnt, c_cnt, ck)), caption_style),
            ])

        # 3. Air Quality
        p_aqi = env_data.get("aqi") if env_data and env_data.get("aqi_scale", "US AQI") == "US AQI" else None
        c_aqi = comparison_data.get("aqi") if has_real_comp else None
        p_aqi_str, c_aqi_str = _aqi_label(p_aqi), _aqi_label(c_aqi)
        if p_aqi is not None and c_aqi is not None and comparable.get("environment"):
            aqi_diff = int(round(float(p_aqi) - float(c_aqi)))
            aqi_note = ("Same regional estimate" if aqi_diff == 0 else
                        f"{abs(aqi_diff)} points higher in {locality_name if aqi_diff > 0 else comp_display}")
        else:
            aqi_note = "Cannot compare"

        comp_rows.append([
            Paragraph("Air Quality (US AQI)", body_style),
            Paragraph(_clean_text(p_aqi_str), body_style),
            Paragraph(_clean_text(c_aqi_str), body_style),
            Paragraph(_clean_text(aqi_note), caption_style),
        ])

        # 4. Groundwater
        p_wcat = water_data.get("assessment_category") if water_data else None
        p_wmandal = water_data.get("mandal_name") if water_data else None
        p_water_lbl = _water_classification(water_data or {}, comparison=True)

        if has_real_comp and comparison_data.get("water_category"):
            c_wcat = comparison_data.get("water_category")
            c_wmandal = comparison_data.get("water_mandal")
            c_water_lbl = _water_classification({
                "assessment_category": c_wcat, "mandal_name": c_wmandal,
                "district_name": comparison_data.get("water_district"),
                "category_year": comparison_data.get("water_category_year"),
                "district_year": comparison_data.get("water_district_year"),
            }, comparison=True)
            aligned = p_wcat and comparable.get("water")
            water_note = ("Same category" if p_wcat == c_wcat else "Different categories") if aligned else "Check year and area"
        else:
            c_water_lbl = "Unavailable"
            water_note = "Cannot compare"

        comp_rows.append([
            Paragraph("Groundwater extraction", body_style),
            Paragraph(_clean_text(p_water_lbl), body_style),
            Paragraph(_clean_text(c_water_lbl), body_style),
            Paragraph(_clean_text(water_note), caption_style),
        ])

        t_comp = Table(comp_rows, colWidths=[132.0, 126.0, 126.0, 148.0], repeatRows=1)  # = 532.0 pt
        comp_styles = [
            ("BACKGROUND", (0, 0), (-1, 0), C_ALABASTER),
            ("BOX", (0, 0), (-1, -1), 0.5, C_STONE),
            ("LINEBELOW", (0, 0), (-1, -1), 0.5, C_STONE),
            ("LINEAFTER", (0, 0), (-2, -1), 0.5, C_STONE),
            ("TOPPADDING", (0, 0), (-1, -1), 2.0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2.0),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]
        for idx in range(2, len(comp_rows), 2):
            comp_styles.append(("BACKGROUND", (0, idx), (-1, idx), C_ALABASTER))
        t_comp.setStyle(TableStyle(comp_styles))

        story.append(
            KeepTogether([
                *_section_header_flowables(
                    f"{display_name} vs {_compact_name(comp_display)}",
                    f"Mapped counts within {radius} (nearest straight-line distance). More listings do not establish quality."
                    + (" The second postal centre is approximate." if (postal_context or {}).get("comparison") else "")
                    + " Groundwater categories do not assess drinking water.",
                ),
                t_comp,
                Spacer(1, 4),
            ])
        )

    if has_checklist:
        questions = list(dict.fromkeys(checklist_questions or []))
        rows = []
        for index in range(0, len(questions), 2):
            pair = questions[index:index + 2]
            row = []
            for question in pair:
                row.extend([_checkbox_drawing(), Paragraph(_clean_text(question), body_style)])
            rows.append(row if len(pair) == 2 else [*row, "", ""])
        checklist = Table(rows, colWidths=[17, 249, 17, 249], splitInRow=1)
        checklist.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("LINEABOVE", (0, 0), (-1, -1), .5, C_STONE),
            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(KeepTogether([*_section_header_flowables("Questions for your visit"), checklist]))

    qr_buffer = io.BytesIO()
    segno.make(verification_url).save(qr_buffer, kind="png", scale=6, border=4)
    qr_buffer.seek(0)
    qr_image = ImageReader(qr_buffer)
    map_date = f" · {_indian_date(map_extract_date)}" if map_extract_date else ""
    postal_source = (" Postal records © GeoNames." if any(
        "GeoNames" in item.get("provider", "") for item in (postal_context or {}).values()
    ) else "")
    footer = Paragraph(
        f"Map © OpenStreetMap contributors (ODbL 1.0){_clean_text(map_date)}.{postal_source} "
        "Air and weather via Open-Meteo / ECMWF CAMS. Groundwater © CGWB and TGWD (NDSAP India).<br/>"
        "LocalLens does not verify title or structural condition, broker property or give investment advice.<br/>"
        "<b>Scan to open the record.</b> Compare the file’s SHA-256 with the original PDF digest there to check this copy.",
        style("Sources", 7.9, 10.6, colour=C_SLATE),
    )

    def make_canvas(*args, **kwargs):
        c = NumberedCanvas(*args, **kwargs)
        c.report_id_str = report_id[:8]
        c.locality_label_str = display_name
        c.source_paragraph = footer
        c.qr_image = qr_image
        c.record_url = verification_url
        return c

    doc.build(story, canvasmaker=make_canvas)
    return output_path
