import asyncio
import json
from io import BytesIO
from pathlib import Path

import httpx
from openpyxl import Workbook
from pypdf import PdfWriter
from reportlab.pdfgen import canvas

from services.common.database import get_session_factory
from services.common.models import Incident, SensitivePlace, Ticket, Ward
from services.ingestion.file_import import infer_mapping, parse_upload
from tests.fakes import build_test_app


def test_csv_and_excel_import_mapping() -> None:
    csv_content = b"Description,Lat,Lng,Received Via\nDrain is blocked,17.704,83.300,phone call\n"
    headers, rows = parse_upload("complaints.csv", csv_content)
    assert rows[0][0] == "Drain is blocked"
    assert infer_mapping(headers) == {
        "text": "Description",
        "latitude": "Lat",
        "longitude": "Lng",
        "channel": "Received Via",
        "external_id": None,
        "reported_at": None,
        "language_hint": None,
    }

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["complaint_text", "latitude", "longitude"])
    sheet.append(["Signal is out", 17.71, 83.31])
    stream = BytesIO()
    workbook.save(stream)
    excel_headers, excel_rows = parse_upload("complaints.xlsx", stream.getvalue())
    assert excel_headers[0] == "complaint_text"
    assert excel_rows[0][0] == "Signal is out"

    pdf_table = BytesIO()
    pdf_canvas = canvas.Canvas(pdf_table)
    pdf_canvas.drawString(40, 750, "complaint    latitude    longitude    channel")
    pdf_canvas.drawString(40, 730, "Drain blocked near main road    17.704    83.300    phone call")
    pdf_canvas.save()
    pdf_headers, pdf_rows = parse_upload("complaints.pdf", pdf_table.getvalue())
    assert pdf_headers == ["complaint", "latitude", "longitude", "channel"]
    assert pdf_rows[0][0] == "Drain blocked near main road"

    pdf_writer = PdfWriter()
    pdf_writer.add_blank_page(width=200, height=200)
    pdf_stream = BytesIO()
    pdf_writer.write(pdf_stream)
    try:
        parse_upload("scanned.pdf", pdf_stream.getvalue())
    except ValueError as exc:
        assert "Scanned/image PDFs are not supported" in str(exc)
    else:
        raise AssertionError("A PDF without an extractable table should be rejected.")


def test_upload_replace_and_cross_channel_duplicate_suppression(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'imports.db'}"
    app, _ = build_test_app(
        database_url=database_url,
        seed_data_dir=tmp_path / "seed-data",
    )

    async def run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            token = (
                await client.post(
                    "/auth/login",
                    json={"email": "admin@cityops.local", "password": "admin-dev-password"},
                )
            ).json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}
            viewer_token = (
                await client.post(
                    "/auth/login",
                    json={"email": "viewer@cityops.local", "password": "viewer-dev-password"},
                )
            ).json()["access_token"]
            csv_content = (
                b"complaint,latitude,longitude,channel,external_id,reported_at\n"
                b"Water is leaking from the same pipe,17.704,83.300,"
                b"phone,C-101,2026-12-21T10:00:00\n"
                b"Water is leaking from the same pipe,17.704,83.300,"
                b"whatsapp,C-202,2026-12-21T10:05:00\n"
                b"Traffic signal is out at the main junction,17.710,83.310,"
                b"online review,C-101,2026-12-21T10:06:00\n"
            )

            preview = await client.post(
                "/imports/complaints/preview",
                headers=headers,
                files={"file": ("incoming.csv", csv_content, "text/csv")},
            )
            assert preview.status_code == 200
            mapping = preview.json()["mapping"]
            assert mapping["text"] == "complaint"
            assert preview.json()["row_count"] == 3

            forbidden = await client.post(
                "/imports/complaints/preview",
                headers={"Authorization": f"Bearer {viewer_token}"},
                files={"file": ("incoming.csv", csv_content, "text/csv")},
            )
            assert forbidden.status_code == 403

            invalid_csv = (
                b"complaint,latitude,longitude,channel,external_id,reported_at\n"
                b"Bad coordinate,not-a-number,83.300,phone,BAD-1,2026-12-21T10:00:00\n"
            )
            invalid_import = await client.post(
                "/imports/complaints/replace",
                headers=headers,
                files={"file": ("invalid.csv", invalid_csv, "text/csv")},
                data={"mapping_json": json.dumps(mapping), "confirm": "true"},
            )
            assert invalid_import.status_code == 422
            session_factory = get_session_factory(database_url)
            with session_factory() as session:
                assert session.query(Ticket).count() == 120

            imported = await client.post(
                "/imports/complaints/replace",
                headers=headers,
                files={"file": ("incoming.csv", csv_content, "text/csv")},
                data={"mapping_json": json.dumps(mapping), "confirm": "true"},
            )
            assert imported.status_code == 200, imported.text
            assert imported.json()["imported"] == 2
            assert imported.json()["duplicates_ignored"] == 1

            with session_factory() as session:
                assert session.query(Ticket).count() == 2
                assert session.query(Incident).count() == 2
                assert session.query(Ward).count() == 12
                assert session.query(SensitivePlace).count() == 15
                ticket = session.query(Ticket).filter(Ticket.source == "phone").one()
                assert ticket.source == "phone"
                incident = session.get(Incident, ticket.incident_id)
                assert incident.report_count == 1
                assert any(
                    item.get("action") == "duplicate_ignored" and item.get("source") == "whatsapp"
                    for item in ticket.audit_log
                )

            tickets = await client.get("/tickets", headers=headers)
            assert {item["source"] for item in tickets.json()} == {"phone", "online_review"}

            # Import minimal CSV without optional reported_at / channel / external_id columns
            minimal_csv = b"complaint,latitude,longitude\nStreet light off near park,17.705,83.301\n"
            minimal_map = {
                "text": "complaint",
                "latitude": "latitude",
                "longitude": "longitude",
                "channel": None,
                "external_id": None,
                "reported_at": None,
                "language_hint": None,
            }
            min_res = await client.post(
                "/imports/complaints/replace",
                headers=headers,
                files={"file": ("minimal.csv", minimal_csv, "text/csv")},
                data={"mapping_json": json.dumps(minimal_map), "confirm": "true"},
            )
            assert min_res.status_code == 200, min_res.text
            assert min_res.json()["imported"] == 1
            assert min_res.json()["channels"] == ["other"]

    asyncio.run(run())
