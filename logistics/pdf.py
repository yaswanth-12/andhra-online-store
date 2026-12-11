"""Printable route sheet: stop list in visit order plus a schematic route map (B4.10)."""
import io

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.models import SiteSettings

MAROON = colors.HexColor("#7A1F1F")


class RouteMap(Flowable):
    """Numbered stops and the suggested path, scaled to fit. No map tiles, so it prints anywhere."""

    def __init__(self, store, points, width, height):
        super().__init__()
        self.store, self.points, self.width, self.height = store, points, width, height

    def draw(self):
        c = self.canv
        allpts = ([self.store] if self.store else []) + [(p["lat"], p["lng"]) for p in self.points]
        if not allpts:
            return
        lats = [p[0] for p in allpts]
        lngs = [p[1] for p in allpts]
        pad = 14 * mm
        span_lat = (max(lats) - min(lats)) or 0.01
        span_lng = (max(lngs) - min(lngs)) or 0.01
        scale = min((self.width - 2 * pad) / span_lng, (self.height - 2 * pad) / span_lat)

        def xy(lat, lng):
            return pad + (lng - min(lngs)) * scale, pad + (lat - min(lats)) * scale

        c.setStrokeColor(colors.HexColor("#CCCCCC"))
        c.rect(0, 0, self.width, self.height)
        path = [xy(*self.store)] if self.store else []
        path += [xy(p["lat"], p["lng"]) for p in self.points]
        c.setStrokeColor(MAROON)
        c.setLineWidth(1.5)
        c.setDash(4, 2)
        for a, b in zip(path, path[1:]):
            c.line(a[0], a[1], b[0], b[1])
        c.setDash()
        if self.store:
            x, y = xy(*self.store)
            c.setFillColor(colors.black)
            c.rect(x - 5, y - 5, 10, 10, fill=1)
            c.setFont("Helvetica-Bold", 8)
            c.drawString(x + 7, y - 3, "Central store")
        for p in self.points:
            x, y = xy(p["lat"], p["lng"])
            c.setFillColor(colors.HexColor(p.get("colour", "#7A1F1F")))
            c.circle(x, y, 8, fill=1, stroke=0)
            c.setFillColor(colors.white)
            c.setFont("Helvetica-Bold", 8)
            c.drawCentredString(x, y - 3, str(p["seq"]))
        c.setFillColor(colors.black)
        c.setFont("Helvetica", 7)
        c.drawString(4, 4, "Schematic, not to scale for roads. Use the navigation links for turn-by-turn directions.")


def route_sheet_pdf(route, rows, links):
    s = SiteSettings.get()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
                            title=f"Route {route.name}")
    ss = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=ss["BodyText"], fontSize=8, leading=10)
    h = ParagraphStyle("h", parent=ss["Heading1"], textColor=MAROON, fontSize=16)
    story = [
        Paragraph(f"{s.store_name}: route sheet", h),
        Paragraph(f"<b>{route.name}</b> &nbsp; Date: {route.route_date:%d %b %Y} &nbsp; Staff: {route.staff or 'Not assigned'} "
                  f"&nbsp; Stops: {len(rows)} &nbsp; About {route.total_distance_km} km, {route.total_minutes} min", ss["BodyText"]),
        Paragraph(f"<b>PIN codes and areas:</b> {route.pin_summary()}", ss["BodyText"]),
        Paragraph(f"<b>Start:</b> {s.central_store_address or 'Central store'}", small),
        Spacer(1, 4 * mm),
    ]
    data = [["#", "Order", "Customer", "Phone", "Address", "Items", "Slot / notes"]]
    for r in rows:
        o = r["order"]
        data.append([str(r["seq"]), Paragraph(f"{o.number}<br/>{o.get_priority_display() if o.priority else ''}", small),
                     Paragraph(o.ship_name, small), o.ship_phone, Paragraph(o.address_one_line, small),
                     Paragraph(r["items"], small), Paragraph(" ".join(x for x in [o.delivery_slot_label, o.delivery_notes] if x), small)])
    t = Table(data, colWidths=[8 * mm, 32 * mm, 32 * mm, 24 * mm, 75 * mm, 60 * mm, 40 * mm], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), MAROON), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#BBBBBB")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FFF8EC")]),
    ]))
    story.append(t)
    if links:
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph("<b>Navigation links</b> (one per leg)", ss["BodyText"]))
        for l in links:
            story.append(Paragraph(f'Leg {l["leg"]}, stops {l["from_stop"]} to {l["to_stop"]}: <link href="{l["url"]}" color="blue">{l["url"][:110]}...</link>', small))
    story += [PageBreak(), Paragraph("Route map", h)]
    store = (float(s.central_store_lat), float(s.central_store_lng)) if s.central_store_lat is not None else None
    story.append(RouteMap(store, [{"seq": r["seq"], "lat": r["lat"], "lng": r["lng"], "colour": r["colour"]} for r in rows],
                          doc.width, doc.height - 20 * mm))
    story.append(Paragraph(f"Printed {timezone.localtime():%d %b %Y %H:%M}", small))
    doc.build(story)
    return buf.getvalue()
