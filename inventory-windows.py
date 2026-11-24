"""Audit an exported Rebrickable inventory and build the available local STL library.

Does not create a whole-set plate or print job. Input uses BrickGen's part schema.
"""
import argparse
import csv
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import shutil

from backend.core.ldview_converter import LDViewConverter
from backend.core.stl_orientation import STLOrienter


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory-json',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    rows=json.loads(args.inventory_json.read_text(encoding='utf-8'))
    out=args.output.resolve();(out/'stl').mkdir(parents=True,exist_ok=True)
    cache=out/'geometry-cache';cache.mkdir(exist_ok=True)
    converter=LDViewConverter()
    groups=defaultdict(list)
    for row in rows:
        candidates = row.get('ldraw_ids') or ([row['ldraw_id']] if row.get('ldraw_id') else [])
        row['ldraw_id'] = next((p for p in candidates if converter._find_part_file(p)), row.get('ldraw_id'))
        groups[row.get('ldraw_id')].append(row)
    results={}
    def convert(part):
        if not part:
            return part,('missing','No LDraw mapping supplied; requires a verified mapping or custom/decorated model')
        if not converter._find_part_file(part):
            return part,('missing','Mapped LDraw part absent from the official local library; check official/unofficial updates')
        target=cache/f'{part}.stl'
        if not target.exists():
            if not converter.convert_to_stl(part,target):
                return part,('failed','LDView export failed; inspect converter diagnostics')
            if not STLOrienter().apply_absolute_rotation(target,-90,0,0):
                return part,('failed','Orientation failed')
        return part,('converted_review_required','Raw LDraw surface mesh; verify manifoldness and fit before printing; decoration colours are not encoded in STL')
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(convert,p) for p in groups]
        for i,future in enumerate(as_completed(futures),1):
            part,status=future.result();results[part]=status
            if i%20==0:
                print(f'Checked {i}/{len(futures)} unique geometry mappings',flush=True)
    fields=['part_id','name','colour','colour_rgb','quantity','ldraw_id','ldraw_alternative_ids','external_ids','lego_element_id','colour_id','conversion_status','reason','stl_file']
    records=[]
    for row in rows:
        part=row.get('ldraw_id');status,reason=results[part]
        filename=''
        if status.startswith('converted'):
            filename=f"stl/{row['part_num']}__{part}.stl"
            dest=out/filename
            if not dest.exists():
                shutil.copy2(cache/f'{part}.stl',dest)
        records.append(dict(zip(fields,[row['part_num'],row['name'],row['color'],row.get('color_rgb',''),row['quantity'],part or '',
            json.dumps(row.get('ldraw_ids',[])),json.dumps(row.get('external_ids',{})),row.get('element_id',''),row.get('color_id',''),status,reason,filename])))
    for name,data in [('inventory.csv',records),('missing_parts.csv',[r for r in records if not r['stl_file']])]:
        with (out/name).open('w',newline='',encoding='utf-8-sig') as f:
            writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(data)
    stats={'inventory_rows':len(rows),'unique_part_ids':len({r['part_num'] for r in rows}),
           'total_pieces':sum(r['quantity'] for r in rows),
           'converted_pieces':sum(r['quantity'] for r in records if r['stl_file']),
           'missing_pieces':sum(r['quantity'] for r in records if not r['stl_file']),
           'converted_unique_part_ids':len({r['part_id'] for r in records if r['stl_file']}),
           'unique_geometry_mappings':len(groups)-(None in groups),
           'converted_unique_geometries':sum(v[0].startswith('converted') for v in results.values()),
           'alternate_ids_complete':False,'whole_set_3mf_generated':False}
    (out/'coverage.json').write_text(json.dumps(stats,indent=2),encoding='utf-8')
    print(json.dumps(stats,indent=2))


if __name__=='__main__':
    main()
