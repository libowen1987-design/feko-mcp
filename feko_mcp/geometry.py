"""Parametric CAD construction Lua generation for Altair Feko CADFEKO.

Generates Lua API calls for: parts, ports, materials, multilayer substrates,
infinite planes, PEC coatings, and boolean operations.

Bind a wire port to the Wire object belonging to the selected geometry.
"""


def _escape(value: str) -> str:
    return (value.replace("\\", "\\\\").replace('"', '\\"')
            .replace("\r", "\\r").replace("\n", "\\n").replace("\t", "\\t"))


def _lua_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        return f'"{_escape(value)}"'
    if isinstance(value, (list, tuple)):
        items = ", ".join(_lua_value(v) for v in value)
        return f"{{{items}}}"
    raise TypeError(f"Cannot convert {type(value)} to Lua literal")


# ---------------------------------------------------------------------------
# Global parameter table
# ---------------------------------------------------------------------------

def global_parameters(
    *,
    length_unit: float = 1.0,
    frequency_start: str = "1e8",
    frequency_stop: str = "1e9",
    frequency_step: str = "1e7",
    mesh_edge_length: str = "0.05",
    wire_radius: str = "0.001",
    eps_r: float = 1.0,
    mu_r: float = 1.0,
    conductivity: str = "0.0",
    loss_tangent: float = 0.0,
) -> str:
    """Generate the global parameter table at the top of the Lua script."""
    return f"""-- Global parametric variables
params = {{
    length_unit        = {_lua_value(length_unit)},
    frequency_start    = {_lua_value(frequency_start)},
    frequency_stop     = {_lua_value(frequency_stop)},
    frequency_step     = {_lua_value(frequency_step)},
    mesh_edge_length   = {_lua_value(mesh_edge_length)},
    wire_radius        = {_lua_value(wire_radius)},
    eps_r              = {_lua_value(eps_r)},
    mu_r               = {_lua_value(mu_r)},
    conductivity       = {_lua_value(conductivity)},
    loss_tangent       = {_lua_value(loss_tangent)},
}}
"""


# ---------------------------------------------------------------------------
# Geometry primitives (returned as {code, var_name})
# ---------------------------------------------------------------------------

def rectangle(label: str, corner_x: float, corner_y: float, corner_z: float,
              width: float, depth: float) -> str:
    """Add a rectangular face. Must be unioned before use with ports."""
    return (
        f"corner_{label} = cf.Point({corner_x}, {corner_y}, {corner_z})\n"
        f'{label} = project.Contents.Geometry:AddRectangle(corner_{label}, {width}, {depth})\n'
        f'{label}.Label = "{label}"'
    )


def line(label: str, x1: float, y1: float, z1: float,
         x2: float, y2: float, z2: float) -> str:
    """Add a wire segment. Must be unioned before use with ports."""
    return (
        f"start_{label} = cf.Point({x1}, {y1}, {z1})\n"
        f"end_{label} = cf.Point({x2}, {y2}, {z2})\n"
        f'{label} = project.Contents.Geometry:AddLine(start_{label}, end_{label})\n'
        f'{label}.Label = "{label}"'
    )


def sphere(label: str, center_x: float, center_y: float, center_z: float,
           radius: float) -> str:
    return (
        f"center_{label} = cf.Point({center_x}, {center_y}, {center_z})\n"
        f'{label} = project.Contents.Geometry:AddSphere(center_{label}, {radius})\n'
        f'{label}.Label = "{label}"'
    )


def cylinder(label: str, base_x: float, base_y: float, base_z: float,
             axis_x: float, axis_y: float, axis_z: float, radius: float) -> str:
    return (
        f"base_{label} = cf.Point({base_x}, {base_y}, {base_z})\n"
        f"axis_{label} = cf.Point({axis_x}, {axis_y}, {axis_z})\n"
        f'{label} = project.Contents.Geometry:AddCylinder(base_{label}, axis_{label}, {radius})\n'
        f'{label}.Label = "{label}"'
    )


def cuboid(label: str, corner_x: float, corner_y: float, corner_z: float,
           width: float, depth: float, height: float) -> str:
    return (
        f"corner_{label} = cf.Point({corner_x}, {corner_y}, {corner_z})\n"
        f'{label} = project.Contents.Geometry:AddCuboid(corner_{label}, {width}, {depth}, {height})\n'
        f'{label}.Label = "{label}"'
    )


def polygon(label: str, points: list[tuple[float, float, float]]) -> str:
    pt_defs = "\n".join(
        f"pt_{label}_{i} = cf.Point({x}, {y}, {z})"
        for i, (x, y, z) in enumerate(points)
    )
    pt_list = ", ".join(f"pt_{label}_{i}" for i in range(len(points)))
    return (
        f"{pt_defs}\n"
        f'{label} = project.Contents.Geometry:AddPolygon({{{pt_list}}})\n'
        f'{label}.Label = "{label}"'
    )


# ---------------------------------------------------------------------------
# Union — required before AddWirePort
# ---------------------------------------------------------------------------

def union_all(element_labels: list[str], union_name: str = "model") -> str:
    """Union all geometry parts. After this, access X.Wires[N] and X.Faces[N].

    In Feko Lua API, Union() auto-collects all previously created geometry.
    No explicit :Add() calls needed.
    Wire/Face indices follow creation order of 'line'/'rectangle' elements.
    """
    return (
        f'{union_name} = project.Geometry:Union()\n'
        f'{union_name}.Label = "{union_name}"'
    )

def union_single(element_label: str) -> str:
    """Union a single element to get its Wire/Face reference.

    Note: Union() auto-collects all previously created geometry.
    To union a single element, ensure it was the last geometry created.
    """
    return (
        f'{element_label}_union = project.Geometry:Union()\n'
        f'{element_label}_union.Label = "{element_label}_union"'
    )


# ---------------------------------------------------------------------------
# Ports — reference union.Wires[N] for wire ports
# ---------------------------------------------------------------------------

def wire_port(label: str, wire_ref: str, location: str = "End") -> str:
    """Add a wire port. wire_ref should be like 'model.Wires[1]'."""
    loc_map = {
        "Start": "cf.Enums.WirePortLocationEnum.Start",
        "End": "cf.Enums.WirePortLocationEnum.End",
        "Middle": "cf.Enums.WirePortLocationEnum.Middle",
    }
    return (
        f'{label} = project.Contents.Ports:AddWirePort({wire_ref})\n'
        f'{label}.Location = {loc_map[location]}'
    )


def edge_port(label: str, edge_ref: str) -> str:
    """Add an edge port. edge_ref should be like 'model.Edges[1]'."""
    return (
        f'{label} = project.Ports:AddEdgePort({edge_ref})\n'
        f'{label}.Label = "{label}"'
    )


# ---------------------------------------------------------------------------
# Materials and dielectrics
# ---------------------------------------------------------------------------

def dielectric(label: str, eps_r: float = 2.2, mu_r: float = 1.0,
               conductivity: str = "0.0", loss_tangent: float = 0.0) -> str:
    """Create a dielectric medium. Uses simplified constructor when possible.

    In Feko 2022.2 Lua API, LossTangent requires DefinitionMethod=FrequencyIndependent
    and ConductivityType=LossTangent.
    """
    cond = float(conductivity)
    if loss_tangent > 0 and cond == 0.0:
        # Use LossTangent mode
        return (
            f'{label} = project.Definitions.Media.Dielectric:'
            f'AddDielectric({_lua_value(eps_r)}, {_lua_value(loss_tangent)}, 0.0)\n'
            f'{label}.Label = "{label}"'
        )
    else:
        # Use Conductivity mode
        return (
            f"props_{label} = cf.Dielectric.GetDefaultProperties()\n"
            f'props_{label}.Label = "{label}"\n'
            f"props_{label}.DielectricModelling.DefinitionMethod = "
            f"cf.Enums.MediumDielectricDefinitionMethodEnum.FrequencyIndependent\n"
            f"props_{label}.DielectricModelling.RelativePermittivity = {_lua_value(eps_r)}\n"
            f"props_{label}.DielectricModelling.RelativePermeability = {_lua_value(mu_r)}\n"
            f"props_{label}.DielectricModelling.ConductivityType = "
            f"cf.Enums.MediumDielectricConductivityTypeEnum.Conductivity\n"
            f"props_{label}.DielectricModelling.Conductivity = {_lua_value(conductivity)}\n"
            f'{label} = project.Media:AddDielectric(props_{label})'
        )


def multilayer_substrate(layers: list[dict]) -> str:
    lines = [
        'project.GroundPlane.DefinitionMethod = '
        'cf.Enums.GroundPlaneDefinitionMethodEnum.MultilayerSubstrate'
    ]
    for layer in layers:
        idx = layer["index"]
        mat = layer.get("material", "None")
        thickness = layer.get("thickness", "0.001")
        diel = layer.get("dielectric", "nil")
        lines.append(
            f'project.GroundPlane.Layers:Add({idx}, "{mat}", "{thickness}", {diel})'
        )
    return "\n".join(lines)


def infinite_plane(label: str, method: str = "PEC") -> str:
    return (
        f"project.GroundPlane.DefinitionMethod = "
        f"cf.Enums.GroundPlaneDefinitionMethodEnum.{method}\n"
        f'project.GroundPlane.Label = "{label}"'
    )
