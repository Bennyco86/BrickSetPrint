"""Authenticated combined workflow endpoints; downloads use exact allowlisted files."""
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from backend.auth import get_current_user
from backend.config import settings
from backend.core.ldview_converter import LDViewConverter
from backend.core import printed_artwork
from backend.core.workflow import normalize_set_num, workflow_service

router = APIRouter(prefix="/workflow", dependencies=[Depends(get_current_user)])


class ArtworkRequest(BaseModel):
    accept: bool = False


class SetRequest(BaseModel):
    set_num: str = "43015-1"
    refresh: bool = False


def valid_set(value):
    try:
        return normalize_set_num(value)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.get("/status")
def get_status(set_num: str = "43015-1"):
    set_num = valid_set(set_num)
    try:
        LDViewConverter()._executable()
        converter_ready = True
    except (FileNotFoundError, OSError):
        converter_ready = False
    return {"set_num": set_num, "api_key_configured": bool(settings.rebrickable_api_key.strip()),
            "ldraw_ready": (settings.ldraw_library_path / "parts").is_dir(),
            "converter_ready": converter_ready, "printed_artwork": printed_artwork.status(), "inventory": workflow_service.snapshot(set_num),
            "job": workflow_service.last_job(set_num), "files": workflow_service.files(set_num)}


async def inventory_result(set_num, refresh):
    try:
        return await workflow_service.inventory(valid_set(set_num), refresh=refresh)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    except RuntimeError as error:
        raise HTTPException(409 if "current workflow" in str(error) else 502, str(error)) from None


@router.get("/inventory")
async def get_inventory(set_num: str = "43015-1", refresh: bool = False):
    return await inventory_result(set_num, refresh)


@router.post("/inventory")
async def fetch_inventory(body: SetRequest):
    return await inventory_result(body.set_num, body.refresh)


def start_job(set_num, kind):
    try:
        job = workflow_service.start(valid_set(set_num), kind)
        job["status_url"] = f"/api/workflow/jobs/{job['job_id']}"
        return job
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    except RuntimeError as error:
        raise HTTPException(409, str(error)) from None


@router.get("/printed-artwork")
def get_printed_artwork():
    return printed_artwork.status()


@router.post("/printed-artwork", status_code=202)
def turn_on_printed_artwork(body: ArtworkRequest):
    """Opt-in only: downloads the LDD artwork pack after the user agrees to the notice. Goes online."""
    try:
        return printed_artwork.start(body.accept)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.post("/library", status_code=202)
def build_library(body: SetRequest):
    return start_job(body.set_num, "library")


@router.post("/sources", status_code=202)
def find_missing_sources(body: SetRequest):
    """Ask the other part sources for shapes the official library lacks. This one goes online."""
    return start_job(body.set_num, "sources")


@router.post("/set", status_code=202)
def build_set_project(body: SetRequest):
    return start_job(body.set_num, "set")


@router.post("/calibration", status_code=202)
def build_calibration(body: SetRequest):
    return start_job(body.set_num, "calibration")


@router.post("/open/{set_num}/{target}")
def open_on_this_computer(set_num: str, target: str, part: int = 1):
    """target: 'folder' (the set's files in Explorer), 'bambu' or 'orca' (the full-set file in that slicer)."""
    try:
        return {"opened": workflow_service.open_target(valid_set(set_num), target, part=part)}
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    except OSError:
        raise HTTPException(500, "Windows could not open it") from None


@router.put("/instructions/{set_num}")
async def add_instructions(set_num: str, request: Request):
    """Store a building-instructions PDF (sent as the raw request body) for the full-set file."""
    chunks = [chunk async for chunk in request.stream() if chunk]
    try:
        name = workflow_service.add_instructions(valid_set(set_num), chunks)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    return {"stored": name, "files": workflow_service.files(valid_set(set_num))}


@router.delete("/instructions/{set_num}")
def remove_instructions(set_num: str):
    workflow_service.remove_instructions(valid_set(set_num))
    return {"files": workflow_service.files(valid_set(set_num))}


@router.get("/jobs/{job_id}")
def get_job(job_id: str):
    try:
        return workflow_service.job(job_id)
    except KeyError:
        raise HTTPException(404, "Workflow job not found") from None


@router.get("/download/{set_num}/{filename}")
def get_download(set_num: str, filename: str):
    try:
        path = workflow_service.download(valid_set(set_num), filename)
    except ValueError:
        raise HTTPException(400, "Unknown workflow file") from None
    except FileNotFoundError:
        raise HTTPException(404, "Workflow file is not available") from None
    media = {".csv": "text/csv", ".json": "application/json", ".md": "text/markdown",
             ".zip": "application/zip", ".3mf": "model/3mf", ".pdf": "application/pdf"}.get(path.suffix)
    return FileResponse(path, media_type=media, filename=path.name)
