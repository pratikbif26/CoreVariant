"""Build the 3D nucleosome on the home page from PDB 1KX5. Run offline, not by the app.

    pip install -r scripts/requirements-model.txt
    python scripts/build_nucleosome.py 1kx5.pdb nucleosome-raw.glb
    npx @gltf-transform/cli meshopt nucleosome-raw.glb web/nucleosome.glb
    (the same with --lite for web/nucleosome-lite.glb, used on phones)

The structure is from https://files.rcsb.org/download/1KX5.pdb
(Davey et al. 2002, J Mol Biol 319:1097). Ambient occlusion is baked into vertex colours.
"""
import sys

import numpy as np
import trimesh
from fast_simplification import simplify
from scipy import ndimage
from scipy.interpolate import CubicSpline
from scipy.spatial import ConvexHull, cKDTree
from skimage.measure import marching_cubes

PROTEIN, DNA = set("ABCDEFGH"), ("I", "J")
RADII = {"C": 1.7, "N": 1.55, "O": 1.52, "S": 1.8, "P": 1.8}
SCALE = 1 / 50  # ångström to scene units
RING = {"N1", "C2", "N3", "C4", "C5", "C6", "N7", "C8", "N9"}


def read(path):
    atoms = []
    for line in open(path):
        if line.startswith("ATOM"):
            element = line[76:78].strip() or line[12:16].strip()[0]
            if element != "H":
                atoms.append((line[21], int(line[22:26]), line[12:16].strip(), element,
                              (float(line[30:38]), float(line[38:46]), float(line[46:54]))))
    return atoms


def aligned(atoms):
    """Centre on the DNA and turn the superhelix axis to face the camera (+z)."""
    phosphates = np.array([a[4] for a in atoms if a[0] in DNA and a[2] == "P"])
    centre = phosphates.mean(0)
    _, _, axes = np.linalg.svd(phosphates - centre)
    basis = np.array([axes[0], axes[1], axes[2]])
    if np.linalg.det(basis) < 0:
        basis[1] *= -1
    return [(c, r, n, e, (np.array(p) - centre) @ basis.T * SCALE) for c, r, n, e, p in atoms]


def surface(atoms, faces_wanted, spacing=0.68 * SCALE, probe=1.4 * SCALE):
    """Solvent-excluded surface: grow each atom by the probe, then take the probe back off."""
    xyz = np.array([a[4] for a in atoms])
    radius = np.array([RADII.get(a[3], 1.7) for a in atoms]) * SCALE + probe
    low = xyz.min(0) - radius.max() - 4 * spacing
    shape = np.ceil((xyz.max(0) + radius.max() + 4 * spacing - low) / spacing).astype(int)
    grown = np.zeros(shape, bool)
    for point, r in zip(xyz, radius):
        first = np.maximum(((point - r - low) / spacing).astype(int), 0)
        last = np.minimum(((point + r - low) / spacing).astype(int) + 2, shape)
        axes = [low[i] + np.arange(first[i], last[i]) * spacing - point[i] for i in range(3)]
        gx, gy, gz = np.meshgrid(*axes, indexing="ij")
        grown[first[0]:last[0], first[1]:last[1], first[2]:last[2]] |= gx**2 + gy**2 + gz**2 <= r**2
    depth = ndimage.distance_transform_edt(grown) * spacing
    field = ndimage.gaussian_filter((depth - probe).astype(np.float32), 0.75)
    vertices, faces, _, _ = marching_cubes(field, 0.0, spacing=(spacing,) * 3)
    mesh = trimesh.Trimesh(vertices + low, faces[:, ::-1])
    vertices, faces = simplify(mesh.vertices.astype(np.float32), mesh.faces,
                               target_reduction=1 - faces_wanted / len(mesh.faces))
    mesh = trimesh.Trimesh(vertices, faces)
    trimesh.smoothing.filter_taubin(mesh, iterations=6)
    if mesh.volume < 0:
        mesh.invert()
    return mesh


def residues(atoms, chain):
    found = {}
    for c, number, name, _, p in atoms:
        if c == chain:
            found.setdefault(number, {})[name] = p
    return [found[n] for n in sorted(found)]


def unit(v):
    return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-9)


def sweep(path, side, width, thickness, sides=12):
    """A tube with an elliptical cross-section along `path`, its wide axis following `side`."""
    tangent = unit(np.gradient(path, axis=0))
    side = unit(side - tangent * np.sum(side * tangent, axis=1, keepdims=True))
    up = np.cross(tangent, side)
    angle = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    taper = np.minimum(1, np.minimum(np.arange(len(path)), np.arange(len(path))[::-1]) / 6 + 0.35)
    ring = (side[:, None, :] * (np.cos(angle) * width)[None, :, None]
            + up[:, None, :] * (np.sin(angle) * thickness)[None, :, None]) * taper[:, None, None]
    vertices = (path[:, None, :] + ring).reshape(-1, 3)
    faces = []
    for i in range(len(path) - 1):
        for j in range(sides):
            a, b = i * sides + j, i * sides + (j + 1) % sides
            faces += [(a, b, b + sides), (a, b + sides, a + sides)]
    for end, centre, flip in ((0, path[0], True), ((len(path) - 1) * sides, path[-1], False)):
        index = len(vertices)
        vertices = np.vstack([vertices, centre])
        for j in range(sides):
            face = (end + j, end + (j + 1) % sides, index)
            faces.append(face if not flip else face[::-1])
    mesh = trimesh.Trimesh(vertices, faces, process=False)
    mesh.fix_normals()
    return mesh


def backbone(strand):
    points = np.array([r.get("P", r.get("C5'")) for r in strand])
    sugars = np.array([r["C1'"] for r in strand])
    along = np.arange(len(points))
    fine = np.linspace(0, len(points) - 1, len(points) * 10)
    path = CubicSpline(along, points)(fine)
    toward = CubicSpline(along, unit(np.cross(np.gradient(points, axis=0), sugars - points)))(fine)
    return sweep(path, toward, 2.1 * SCALE, 0.75 * SCALE)


def base(residue, size=1.18):
    """The base as a flat rounded plate, plus a short rod back to the strand."""
    ring = np.array([p for name, p in residue.items() if name in RING])
    centre = ring.mean(0)
    normal = np.linalg.svd(ring - centre)[2][2]
    grown = centre + (ring - centre) * size
    slab = np.vstack([grown + normal * 0.55 * SCALE * size, grown - normal * 0.55 * SCALE * size])
    corners = np.vstack([slab + offset for offset in trimesh.creation.icosphere(1, 0.45 * SCALE).vertices])
    hull = ConvexHull(corners)
    plate = trimesh.Trimesh(corners, hull.simplices)
    plate.fix_normals()
    start, end = residue.get("P", residue["C5'"]), residue["C1'"]
    rods = [trimesh.creation.cylinder(radius=0.6 * SCALE, segment=np.array(pair), sections=8)
            for pair in ((start, end), (end, centre))]
    return [plate, *rods]


def bake_occlusion(meshes, spacing=1.2 * SCALE):
    """How enclosed each vertex is, sampled through an occupancy grid of the whole model."""
    points = np.vstack([trimesh.sample.sample_surface_even(m, 60000, seed=1)[0] for m in meshes])
    points = np.vstack([points, meshes[0].vertices])
    low = points.min(0) - 14 * SCALE
    shape = np.ceil((points.max(0) - low + 14 * SCALE) / spacing).astype(int)
    grid = np.zeros(shape, bool)
    grid[tuple(((points - low) / spacing).astype(int).T)] = True
    grid = ndimage.binary_closing(grid, iterations=1) | grid
    grid |= ndimage.binary_fill_holes(grid)

    k = np.arange(64) + 0.5
    polar, azimuth = np.arccos(1 - 2 * k / 64), np.pi * (1 + 5**0.5) * k
    directions = np.c_[np.sin(polar) * np.cos(azimuth), np.sin(polar) * np.sin(azimuth), np.cos(polar)]
    steps = np.array([1.6, 2.8, 4.5, 7.0, 10.0, 14.0]) * SCALE
    for mesh in meshes:
        normals = mesh.vertex_normals
        hits, total = np.zeros(len(normals)), np.zeros(len(normals))
        for direction in directions:
            weight = np.clip(normals @ direction, 0, None)
            blocked = np.zeros(len(normals), bool)
            for reach in steps:
                at = ((mesh.vertices + normals * spacing + direction * reach - low) / spacing).astype(int)
                at = np.clip(at, 0, np.array(shape) - 1)
                blocked |= grid[tuple(at.T)]
            hits += weight * blocked
            total += weight
        light = np.clip(1 - hits / np.maximum(total, 1e-9), 0.05, 1) ** 1.35
        grey = (light * 255).astype(np.uint8)
        mesh.visual = trimesh.visual.ColorVisuals(mesh, vertex_colors=np.c_[grey, grey, grey, np.full_like(grey, 255)])


def variant_pair(strands):
    """The base pair on the outer rim, front and lower right: the one the story points at."""
    first, second = strands
    tree = cKDTree([r["C1'"] for r in second])
    pairs = [(i, int(tree.query(r["C1'"])[1])) for i, r in enumerate(first)]
    goal = unit(np.array([0.75, -0.3, 0.6]))
    return max(pairs, key=lambda p: (first[p[0]]["C1'"] + second[p[1]]["C1'"]) @ goal)


def main(source, target, lite=False):
    atoms = aligned(read(source))
    strands = [residues(atoms, chain) for chain in DNA]
    chosen = variant_pair(strands)
    bases, variant = [], []
    for index, strand in enumerate(strands):
        for number, residue in enumerate(strand):
            if number == chosen[index]:
                variant.extend(base(residue, 1.5))
            else:
                bases.extend(base(residue))
    meshes = {
        "protein": surface([a for a in atoms if a[0] in PROTEIN], 50000 if lite else 130000),
        "backbone": trimesh.util.concatenate([backbone(s) for s in strands]),
        "bases": trimesh.util.concatenate(bases),
        "variant": trimesh.util.concatenate(variant),
    }
    if lite:  # phones: the same model with fewer triangles
        for name in ("backbone", "bases"):
            mesh = meshes[name]
            mesh.merge_vertices()
            meshes[name] = trimesh.Trimesh(*simplify(mesh.vertices.astype(np.float32), mesh.faces, target_reduction=0.6))
    bake_occlusion(list(meshes.values()))
    scene = trimesh.Scene()
    for name, mesh in meshes.items():
        mesh.vertex_normals  # stored in the file, so the browser does not recompute them
        scene.add_geometry(mesh, node_name=name, geom_name=name)
        print(name, len(mesh.faces), "faces")
    print("variant centre", np.round(meshes["variant"].bounds.mean(0), 3))
    with open(target, "wb") as out:
        out.write(scene.export(file_type="glb", include_normals=True))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], "--lite" in sys.argv)
