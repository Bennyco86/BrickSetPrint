"""Create a six-piece geometry trial without a Rebrickable key or set print job."""
import argparse
import json
from pathlib import Path

import numpy as np
import trimesh

from backend.core.ldview_converter import LDViewConverter
from backend.core.stl_orientation import STLOrienter
from backend.core.threemf_generator import ThreeMFGenerator


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path('calibration'))
    parser.add_argument('--repair-common', action='store_true', help='Bounded cap-and-union repair for the three known trial parts')
    args = parser.parse_args()
    out = args.output.resolve()
    (out / 'stl').mkdir(parents=True, exist_ok=True)
    converter, orienter = LDViewConverter(), STLOrienter()
    records, parts = [], []
    # Two mating pairs and two plates. Colours are reference swatches, not AMS slots.
    for part, qty, expected, rgb in [
        ('3001', 2, [32,16,11.2], '0055BF'),
        ('3003', 2, [16,16,11.2], 'FFFFFF'),
        ('3020', 2, [32,16,4.8], '0055BF'),
    ]:
        target = out / 'stl' / f'{part}.stl'
        if not converter.convert_to_stl(part, target):
            raise RuntimeError(f'Windows export failed for {part}')
        if not orienter.apply_absolute_rotation(target, -90, 0, 0):
            raise RuntimeError(f'Orientation failed for {part}')
        mesh = trimesh.load_mesh(target)
        if not np.allclose(mesh.extents, expected, atol=0.05):
            raise RuntimeError(f'Scale check failed for {part}: {mesh.extents}')
        if args.repair_common:
            from repair_common_ldraw import repair
            repaired = out / 'repaired-stl' / f'{part}.stl'
            repair(target, repaired)
            mesh = trimesh.load_mesh(repaired)
            repaired.write_text(trimesh.exchange.stl.export_stl_ascii(mesh), encoding='ascii')
            target = repaired
        records.append({'part_id':part,'quantity':qty,'reference_rgb':rgb,
                        'extents_mm':mesh.extents.tolist(),
                        'watertight':bool(mesh.is_watertight),
                        'faces':len(mesh.faces)})
        parts.append((target, part, qty, rgb))
    output = out / ('calibration-six-pieces-repaired.3mf' if args.repair_common else 'calibration-six-pieces.3mf')
    if not ThreeMFGenerator(part_spacing=6).generate_3mf(parts, 120, 120, 100, output):
        raise RuntimeError('3MF generation failed')
    (out/'geometry-checks.json').write_text(json.dumps(records,indent=2), encoding='utf-8')
    print(json.dumps({'file':str(output),'objects':6,'checks':records},indent=2))
    if any(not r['watertight'] for r in records):
        print('Mesh repair and slicer verification required before printing.')


if __name__ == '__main__':
    main()
