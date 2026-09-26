from fastapi.testclient import TestClient

from backend.main import create_app
from backend.pipeline.evidence.pdf import markdown_to_pdf


MARKDOWN = """# Evidence Packet — test-incident
*Generated 2026-09-26T00:00:00+00:00*

> Investigative evidence packet, not proof of liability.

## Detection
- Detection time: 2026-09-26T00:00:00Z

## Attribution
- MMSI 672248000 (ULYSSE): posterior 0.6 — possible source

## Uncertainty
- heuristic: posteriors are uncalibrated scenario weights

## Scope
- Investigative evidence packet, not proof of liability.
"""


def test_markdown_to_pdf_preserves_canonical_report_order_and_disclaimer():
    pdf = markdown_to_pdf(MARKDOWN)

    assert pdf.startswith(b"%PDF-1.4")
    assert pdf.endswith(b"%%EOF\n")
    assert b"Evidence Packet" in pdf
    assert pdf.index(b"Detection") < pdf.index(b"Attribution") < pdf.index(b"Uncertainty") < pdf.index(b"Scope")
    assert b"Investigative evidence packet, not proof of liability." in pdf


def test_pdf_endpoint_returns_downloadable_pdf(tmp_path):
    app = create_app(tmp_path)
    client = TestClient(app)
    incident_id = app.state.incident_store.create()["incident_id"]
    app.state.incident_store.write_artifact(incident_id, "evidence/evidence.md", MARKDOWN.encode())

    response = client.get(f"/api/v1/incidents/{incident_id}/evidence/pdf")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert f"evidence-{incident_id}.pdf" in response.headers["content-disposition"]
    assert response.content.startswith(b"%PDF-1.4")
