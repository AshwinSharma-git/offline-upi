"""Dashboard HTML route."""

from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

router = APIRouter(tags=["Dashboard"])

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@router.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    """Serve the interactive UPI Offline Mesh demo dashboard."""
    return templates.TemplateResponse(request, "dashboard.html")
