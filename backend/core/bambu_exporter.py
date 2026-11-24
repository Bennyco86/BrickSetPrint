"""Deliver the independently repaired and Bambu-validated common-part fit test.

This is a verified cache entry, not a promise that arbitrary LDraw surfaces
are manifold. Geometry generation for the set remains a separate reviewed step.
"""
import hashlib
import json
from pathlib import Path
import shutil
import zipfile


CALIBRATION_RESOURCES = Path(__file__).resolve().parents[1] / 'resources' / 'calibration'


def generate_calibration(output_dir: Path) -> dict:
    """Prepare a six-piece native Bambu project without generating a set job."""
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((CALIBRATION_RESOURCES / 'manifest.json').read_text(encoding='utf-8'))
    for name, digest in manifest.items():
        if Path(name).name != name:
            raise ValueError('Invalid calibration resource name')
        resource = CALIBRATION_RESOURCES / name
        if hashlib.sha256(resource.read_bytes()).hexdigest() != digest:
            raise ValueError(f'Calibration cache integrity check failed: {name}')
    project = output_dir / 'calibration-bambu-x2d.3mf'
    shutil.copy2(CALIBRATION_RESOURCES / project.name, project)
    stl_zip = output_dir / 'calibration-stls.zip'
    with zipfile.ZipFile(stl_zip, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name in ('3001.stl', '3003.stl', '3020.stl', 'LDRAW_ATTRIBUTION.md', 'geometry-checks.json', 'cavity-checks.json'):
            archive.write(CALIBRATION_RESOURCES / name, name)
    result = {
        'mode': 'verified_calibration_cache',
        'generated_from_current_set': False,
        'total_pieces': 6,
        'unique_part_ids': 3,
        'parts': [{'part_id': part, 'quantity': 2} for part in ('3001', '3003', '3020')],
        'printer_profile': 'Bambu Lab X2D 0.4 nozzle',
        'material': 'Generic PLA; choose the actual spool in Bambu Studio',
        'ams_spool_assigned': False,
        'validation': {
            'bambu_version': '02.09.01.70',
            'native_project_opened': True,
            'local_slice_succeeded': True,
            'observed_estimate_seconds': 2237,
            'observed_filament_g': 12.47,
            'trial_meshes_watertight': True,
            'cavity_point_checks': 14,
            'physical_fit_tested': False,
        },
        'instructions': [
            'Open the native 3MF in Bambu Studio; it contains six separate objects.',
            'Choose the actual printer and filament spool, then re-slice. For P2S choose its profile.',
            'Keep scale at 100%. Inspect bridges, underside tubes and first-layer flare.',
            'Test cooled parts gently before creating any whole-set print job.',
            'For tight closed bores test small positive hole compensation; for oversized studs test small negative contour compensation.',
            'Change one parameter at a time, starting with 0.02 to 0.05 mm steps; fit is not guaranteed.',
        ],
    }
    report = output_dir / 'calibration-report.json'
    report.write_text(json.dumps(result, indent=2), encoding='utf-8')
    result['files'] = {'calibration_3mf': str(project), 'stl_zip': str(stl_zip), 'report': str(report)}
    return result
