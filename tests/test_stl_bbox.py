from __future__ import annotations

import struct
from pathlib import Path

from catia_agent_mcpv2.backends.real_com import RealComBackend


def test_binary_stl_bbox_vertex_parser(tmp_path: Path) -> None:
    path = tmp_path / "triangle.stl"
    header = b"CATIA MCP v2".ljust(80, b"\0")
    facet = struct.pack(
        "<12fH",
        0.0,
        0.0,
        1.0,
        -2.0,
        3.0,
        4.0,
        5.0,
        -6.0,
        7.0,
        8.0,
        9.0,
        -10.0,
        0,
    )
    path.write_bytes(header + struct.pack("<I", 1) + facet)
    assert RealComBackend._read_stl_vertices(path) == [
        (-2.0, 3.0, 4.0),
        (5.0, -6.0, 7.0),
        (8.0, 9.0, -10.0),
    ]
