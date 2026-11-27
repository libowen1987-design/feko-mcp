"""Mesh rule Lua generation for Altair Feko CADFEKO.

Generates Lua API calls for: global mesh settings, edge/face refinement,
wire radius, mesh export.
"""

from __future__ import annotations


def global_mesh_settings(
    *,
    edge_length: str = "0.05",
    wire_radius: str = "0.001",
    has_wires: bool = True,
    has_faces: bool = False,
) -> str:
    """Set global mesh parameters.

    Maps to cf.Mesher.Settings.* in CADFEKO Lua.
    """
    settings = ["local meshSettings = project.Mesher.Settings",
                "meshSettings.MeshSizeOption = cf.Enums.MeshSizeOptionEnum.Custom"]
    if has_wires:
        settings.extend([f'meshSettings.WireSegmentLength = "{edge_length}"',
                         f'meshSettings.WireRadius = "{wire_radius}"'])
    if has_faces:
        settings.append(f'meshSettings.TriangleEdgeLength = "{edge_length}"')
    return "\n".join(settings)


def edge_refinement(label: str, edge_label: str, mesh_size: str = "0.01") -> str:
    """Apply local edge mesh refinement."""
    return f"""{label} = project.Mesher.Settings.EdgeRefinements:Add({edge_label})
{label}.MeshSize = "{mesh_size}" """


def face_refinement(label: str, face_label: str, mesh_size: str = "0.01") -> str:
    """Apply local face mesh refinement."""
    return f"""{label} = project.Mesher.Settings.FaceRefinements:Add({face_label})
{label}.MeshSize = "{mesh_size}" """


def mesh() -> str:
    """Run the mesher."""
    return "project.Mesher:Mesh()"
