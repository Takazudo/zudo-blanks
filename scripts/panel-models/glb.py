"""A small GLB writer and reader. Standard library only."""
from __future__ import annotations

import json
import struct

FLOAT, U16, U32 = 5126, 5123, 5125
FORMAT = {FLOAT: ("f", 4), U16: ("H", 2), U32: ("I", 4)}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}


class Writer:
    def __init__(self, root: str, extras: dict):
        self.binary = bytearray()
        self.doc = {
            "asset": {"version": "2.0", "generator": "zudo-blanks scripts/panel-models"},
            "scene": 0, "scenes": [{"nodes": [0]}],
            # Coordinates are millimetres, +X right, +Y up, +Z front. glTF counts in metres.
            "nodes": [{"name": root, "scale": [0.001] * 3, "children": [], "extras": extras}],
            "meshes": [], "materials": [], "accessors": [], "bufferViews": [],
        }

    def _view(self, data: bytes, target: int | None = None) -> int:
        while len(self.binary) % 4:
            self.binary.append(0)
        view = {"buffer": 0, "byteOffset": len(self.binary), "byteLength": len(data)}
        if target:
            view["target"] = target
        self.binary += data
        self.doc["bufferViews"].append(view)
        return len(self.doc["bufferViews"]) - 1

    def _accessor(self, data: bytes, component: int, kind: str, target: int, bounds=None) -> int:
        entry = {"bufferView": self._view(data, target), "componentType": component, "type": kind,
                 "count": len(data) // FORMAT[component][1] // WIDTH[kind]}
        if bounds:
            entry["min"], entry["max"] = bounds
        self.doc["accessors"].append(entry)
        return len(self.doc["accessors"]) - 1

    def texture(self, png: bytes) -> int:
        if "samplers" not in self.doc:
            # Trilinear, clamped.
            self.doc.update(samplers=[{"magFilter": 9729, "minFilter": 9987, "wrapS": 33071, "wrapT": 33071}], images=[], textures=[])
        self.doc["images"].append({"mimeType": "image/png", "bufferView": self._view(png)})
        self.doc["textures"].append({"sampler": 0, "source": len(self.doc["images"]) - 1})
        return len(self.doc["textures"]) - 1

    def material(self, name: str, pbr: dict) -> int:
        self.doc["materials"].append({"name": name, "pbrMetallicRoughness": pbr})
        return len(self.doc["materials"]) - 1

    def mesh(self, name: str, material: int, position, normal, index, uv=None) -> None:
        """Arrays are numpy arrays; one node with one primitive."""
        array, element = 34962, 34963
        attributes = {
            "POSITION": self._accessor(position.astype("<f4").tobytes(), FLOAT, "VEC3", array,
                                       (position.astype("<f4").min(0).tolist(), position.astype("<f4").max(0).tolist())),
            "NORMAL": self._accessor(normal.astype("<f4").tobytes(), FLOAT, "VEC3", array),
        }
        if uv is not None:
            attributes["TEXCOORD_0"] = self._accessor(uv.astype("<f4").tobytes(), FLOAT, "VEC2", array)
        component, dtype = (U16, "<u2") if len(position) < 65535 else (U32, "<u4")
        indices = self._accessor(index.astype(dtype).tobytes(), component, "SCALAR", element)
        self.doc["meshes"].append({"name": name, "primitives": [{"attributes": attributes, "indices": indices, "material": material}]})
        self.doc["nodes"].append({"name": name, "mesh": len(self.doc["meshes"]) - 1})
        self.doc["nodes"][0]["children"].append(len(self.doc["nodes"]) - 1)

    def bytes(self) -> bytes:
        while len(self.binary) % 4:
            self.binary.append(0)
        self.doc["buffers"] = [{"byteLength": len(self.binary)}]
        text = json.dumps(self.doc, separators=(",", ":")).encode()
        text += b" " * (-len(text) % 4)
        total = 12 + 8 + len(text) + 8 + len(self.binary)
        return b"".join([struct.pack("<4sII", b"glTF", 2, total), struct.pack("<I4s", len(text), b"JSON"), text,
                         struct.pack("<I4s", len(self.binary), b"BIN\0"), bytes(self.binary)])


class Model:
    """Reads back what a viewer would see, in millimetres."""

    def __init__(self, data: bytes):
        magic, version, length = struct.unpack_from("<4sII", data)
        if magic != b"glTF" or version != 2 or length != len(data):
            raise ValueError("Not a complete GLB 2.0 file")
        size = struct.unpack_from("<I", data, 12)[0]
        self.doc = json.loads(data[20:20 + size])
        self.binary = data[20 + size + 8:]

    def node(self, suffix: str) -> dict | None:
        return next((n for n in self.doc["nodes"] if n["name"].endswith(suffix) and "mesh" in n), None)

    def _read(self, accessor: int) -> list[tuple]:
        entry = self.doc["accessors"][accessor]
        width = WIDTH[entry["type"]]
        letter, _ = FORMAT[entry["componentType"]]
        offset = self.doc["bufferViews"][entry["bufferView"]]["byteOffset"]
        flat = struct.unpack_from(f"<{entry['count'] * width}{letter}", self.binary, offset)
        return list(zip(*[iter(flat)] * width))

    def geometry(self, node: dict) -> tuple[list[tuple], list[tuple]]:
        """World millimetres and triangles."""
        primitive = self.doc["meshes"][node["mesh"]]["primitives"][0]
        scale = self.doc["nodes"][0]["scale"][0] * 1000
        points = [tuple(c * scale for c in p) for p in self._read(primitive["attributes"]["POSITION"])]
        flat = [i for (i,) in self._read(primitive["indices"])]
        return points, list(zip(*[iter(flat)] * 3))

    def uv(self, node: dict) -> list[tuple] | None:
        attributes = self.doc["meshes"][node["mesh"]]["primitives"][0]["attributes"]
        return self._read(attributes["TEXCOORD_0"]) if "TEXCOORD_0" in attributes else None

    def loops(self, node: dict) -> list[list[tuple]]:
        """Closed borders of a face: the board outline first, then every opening."""
        points, triangles = self.geometry(node)
        edges = {(a, b) for t in triangles for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))}
        following = {a: b for a, b in edges if (b, a) not in edges}
        result = []
        while following:
            start, at = next(iter(following.items()))
            del following[start]
            ring = [points[start]]
            while at != start:
                ring.append(points[at])
                at = following.pop(at)
            result.append(ring)
        return sorted(result, key=lambda r: -(max(p[0] for p in r) - min(p[0] for p in r)) * (max(p[1] for p in r) - min(p[1] for p in r)))
