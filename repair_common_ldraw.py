"""Bounded exact cap-and-union experiment for common LDraw bricks.

Accept only convex circular planar stud boundaries or concentric paired rings.
Never voxelise or cap the overall underside opening.
"""
from pathlib import Path
import json
import numpy as np
import trimesh
import manifold3d as mf


def boundary_loops(mesh):
    _, indices, counts = np.unique(mesh.edges_sorted, axis=0,
                                   return_index=True, return_counts=True)
    edges = mesh.edges[indices[counts == 1]]
    nxt = {int(a): int(b) for a, b in edges}
    if len(nxt) != len(edges):
        raise ValueError("non-simple boundary")
    loops = []
    while nxt:
        first = next(iter(nxt))
        loop = [first]
        current = nxt.pop(first)
        while current != first:
            loop.append(current)
            current = nxt.pop(current)
        loops.append(np.array(loop))
    return loops


def ring_info(vertices):
    if np.ptp(vertices[:, 2]) > 1e-5:
        raise ValueError("boundary is not horizontal")
    center = vertices.mean(axis=0)
    radii = np.linalg.norm(vertices[:, :2] - center[:2], axis=1)
    if radii.min() < 0.1 or np.ptp(radii) > 1e-4:
        raise ValueError("boundary is not a circular ring")
    return center, radii.mean()


def cap_component(component):
    if component.is_watertight:
        return component.copy(), "already closed"
    loops = boundary_loops(component)
    info = [ring_info(component.vertices[loop]) for loop in loops]
    vertices = component.vertices.tolist()
    faces = component.faces.tolist()
    if len(loops) == 1:
        # Stud only: bottom boundary at the global body top, z=0.
        loop = loops[0]
        if abs(info[0][0][2]) > 1e-5 or component.bounds[1, 2] <= 0:
            raise ValueError("single ring is not a stud base")
        center_id = len(vertices)
        vertices.append(info[0][0].tolist())
        for i, a in enumerate(loop):
            b = loop[(i + 1) % len(loop)]
            faces.append([int(b), int(a), center_id])
        change = "closed planar stud base disk at z=0"
    elif len(loops) == 2:
        # Underside tube: top rings meet the existing shell ceiling.
        if not np.allclose(info[0][0], info[1][0], atol=1e-5):
            raise ValueError("tube rings are not concentric/copanar")
        if info[0][0][2] <= component.bounds[0, 2] + 1e-5:
            raise ValueError("refusing to cap a tube underside")
        outer, inner = ((loops[0], loops[1]) if info[0][1] > info[1][1]
                        else (loops[1], loops[0]))
        if len(outer) != len(inner):
            raise ValueError("ring vertex counts differ")
        # Align corresponding radial directions while preserving outer winding.
        ov = component.vertices[outer]
        iv = component.vertices[inner]
        ocenter = ov.mean(axis=0)
        icenter = iv.mean(axis=0)
        od = ov[:, :2] - ocenter[:2]
        idirs = iv[:, :2] - icenter[:2]
        od /= np.linalg.norm(od, axis=1)[:, None]
        idirs /= np.linalg.norm(idirs, axis=1)[:, None]
        match = np.argmax(od @ idirs.T, axis=1)
        if len(set(match)) != len(match):
            raise ValueError("ambiguous ring correspondences")
        if not np.allclose(np.sum(od * idirs[match], axis=1), 1, atol=1e-8):
            raise ValueError("ring radial directions differ")
        paired = inner[match]
        for i, a in enumerate(outer):
            j = (i + 1) % len(outer)
            b = outer[j]
            c, d = paired[i], paired[j]
            # Reverse outer boundary edge, preserving existing surfaces.
            faces.extend([[int(b), int(a), int(c)],
                          [int(b), int(c), int(d)]])
        change = f"closed tube top annulus at z={info[0][0][2]:g}; underside bore kept"
    else:
        raise ValueError(f"unsupported boundary loop count {len(loops)}")
    result = trimesh.Trimesh(vertices=vertices, faces=faces, process=True)
    if not result.is_watertight or not result.is_winding_consistent:
        raise ValueError("cap failed watertight/winding test")
    if result.volume < 0:
        result.invert()
    return result, change


def repair(source, dest):
    original = trimesh.load_mesh(source)
    components = original.split(only_watertight=False, repair=False)
    solids, changes = [], []
    for component in components:
        closed, change = cap_component(component)
        solid = mf.Manifold(mf.Mesh(
            np.asarray(closed.vertices, dtype=np.float32),
            np.asarray(closed.faces, dtype=np.uint32)))
        if solid.status() != mf.Error.NoError:
            raise ValueError(f"Manifold rejected component: {solid.status()}")
        solids.append(solid)
        changes.append(change)
    union = mf.Manifold.batch_boolean(solids, mf.OpType.Add)
    if union.status() != mf.Error.NoError:
        raise ValueError(f"Union error: {union.status()}")
    out = union.to_mesh()
    mesh = trimesh.Trimesh(out.vert_properties[:, :3], out.tri_verts, process=True)
    body_count = len(mesh.split(only_watertight=False, repair=False))
    if not mesh.is_watertight or not mesh.is_winding_consistent or body_count != 1:
        raise ValueError("union is not one closed body")
    if not np.allclose(mesh.bounds, original.bounds, atol=1e-5):
        raise ValueError("union changed extents")
    dest.parent.mkdir(parents=True, exist_ok=True)
    mesh.export(dest)
    return {"source": str(source), "output": str(dest),
            "bounds": mesh.bounds.tolist(), "extents": mesh.extents.tolist(),
            "watertight": bool(mesh.is_watertight), "body_count": body_count,
            "volume_mm3": float(mesh.volume), "input_components": len(components),
            "changes": changes, "faces": int(len(mesh.faces))}


if __name__ == "__main__":
    root = Path("outputs/output/43015-1/calibration/stl")
    results = [repair(root / f"{part}.stl", Path("work/repaired") / f"{part}.stl")
               for part in ("3001", "3003", "3020")]
    Path("work/repaired/results.json").write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2))
