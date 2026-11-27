"""MCP server for Altair Feko parametric EM simulation.

Tools: generate_model_script (Lua for CADFEKO GUI),
       generate_pre_file (.pre for CLI: prefeko + runfeko),
       generate_postfeko_script, parse_out_file, parse_mat_file,
       export_results_csv, validate_environment, assemble_script,
       get_geometry_help.
"""

import math
import os
import re
import shutil
from pathlib import Path
from typing import Any, List, Optional

from mcp.server.fastmcp import FastMCP

from . import __version__
from . import geometry as geom
from . import mesh as _mesh
from . import solution as sol
from . import postprocessing as post
from .can_harness import generate_can_harness_script
from .pre_model import build_pre, numeric

mcp = FastMCP(
    "feko-mcp",
    version=__version__,
    description="Altair Feko - Lua/PRE script generation and result parsing",
)

mcp.tool()(generate_can_harness_script)


# ---------------------------------------------------------------------------
# Environment helpers
# ---------------------------------------------------------------------------

def _find_feko_home() -> Optional[str]:
    for var in ("FEKO_HOME", "FEKO_INSTALL_DIR", "ALTAIR_HOME"):
        path = os.environ.get(var)
        if path and Path(path).exists():
            return path
    return None


def _find_solver() -> Optional[str]:
    feko_home = _find_feko_home()
    if feko_home:
        for name in ("runfeko", "runfeko.exe"):
            cand = Path(feko_home) / "bin" / name
            if cand.exists():
                return str(cand)
    for name in ("runfeko", "runfeko.exe"):
        found = shutil.which(name)
        if found:
            return found
    return None


# ---------------------------------------------------------------------------
# Geometry element builder (used by generate_model_script)
# ---------------------------------------------------------------------------

def _build_geom_lua(el: dict, label: str) -> str:
    """Generate Lua fragment for a single geometry element."""
    el_type = el.get("type", "")
    el = {key: numeric(value, key) if key not in {"label", "type", "points"} else value
          for key, value in el.items()}
    if el_type == "rectangle":
        return geom.rectangle(label,
            el.get("corner_x", 0), el.get("corner_y", 0), el.get("corner_z", 0),
            el.get("width", 1.0), el.get("depth", 1.0))
    elif el_type == "line":
        return geom.line(label,
            el.get("x1", 0), el.get("y1", 0), el.get("z1", 0),
            el.get("x2", 0), el.get("y2", 0), el.get("z2", 1))
    elif el_type == "sphere":
        return geom.sphere(label,
            el.get("center_x", 0), el.get("center_y", 0), el.get("center_z", 0),
            el.get("radius", 0.5))
    elif el_type == "cylinder":
        return geom.cylinder(label,
            el.get("base_x", 0), el.get("base_y", 0), el.get("base_z", 0),
            el.get("axis_x", 0), el.get("axis_y", 0), el.get("axis_z", 1),
            el.get("radius", 0.1))
    elif el_type == "cuboid":
        return geom.cuboid(label,
            el.get("corner_x", 0), el.get("corner_y", 0), el.get("corner_z", 0),
            el.get("width", 1), el.get("depth", 1), el.get("height", 1))
    elif el_type == "polygon":
        pts = el.get("points", [])
        if len(pts) >= 3 and all(len(point) == 3 for point in pts):
            return geom.polygon(label, [tuple(numeric(coord, "polygon coordinate")
                                              for coord in point) for point in pts])
        raise ValueError("A polygon requires at least three 3D points")
    raise ValueError(f"Unsupported geometry type: {el_type!r}")


# ---------------------------------------------------------------------------
# Tool: validate_environment
# ---------------------------------------------------------------------------

@mcp.tool()
def validate_environment() -> dict:
    """Check FEKO_HOME, solver binary, and PATH. Returns status and any issues."""
    feko_home = _find_feko_home()
    solver = _find_solver()
    issues = []
    if feko_home is None:
        issues.append("FEKO_HOME not set.")
    if solver is None:
        issues.append("runfeko not found. Add Feko bin/ to PATH.")
    return {
        "valid": feko_home is not None and solver is not None,
        "feko_home": feko_home,
        "solver_path": solver,
        "issues": issues,
    }


# ---------------------------------------------------------------------------
# Tool: generate_model_script (Lua -> CADFEKO GUI)
# ---------------------------------------------------------------------------

@mcp.tool()
def generate_model_script(
    model_name: str = "parametric_model",
    frequency_start: str = "1e8",
    frequency_stop: str = "1e9",
    frequency_step: str = "1e7",
    mesh_edge_length: str = "0.05",
    wire_radius: str = "0.001",
    eps_r: float = 1.0,
    mu_r: float = 1.0,
    conductivity: str = "0.0",
    loss_tangent: float = 0.0,
    solver: str = "MoM",
    parallel_enabled: bool = True,
    far_field_3d: bool = True,
    far_field_theta_step: str = "2",
    far_field_phi_step: str = "2",
    s_parameters: bool = False,
    surface_currents: bool = False,
    near_field_requests: Optional[List[dict]] = None,
    geometry_elements: Optional[List[dict]] = None,
    ports: Optional[List[dict]] = None,
    layers: Optional[List[dict]] = None,
) -> str:
    """Generate a CADFEKO Lua model and solver script.

    Geometry types: rectangle, line, sphere, cylinder, cuboid, polygon.
    Port types: wire (wire_label must match a 'line' element label).
    """
    if (not model_name.strip() or any(c in '<>:"/\\|?*' or ord(c) < 32 for c in model_name)):
        raise ValueError("model_name must be a valid file stem")
    f_start = numeric(frequency_start, "frequency_start", positive=True)
    f_stop = numeric(frequency_stop, "frequency_stop", positive=True)
    f_step = numeric(frequency_step, "frequency_step", positive=True)
    edge = numeric(mesh_edge_length, "mesh_edge_length", positive=True)
    radius = numeric(wire_radius, "wire_radius", positive=True)
    intervals = (f_stop - f_start) / f_step
    if not math.isfinite(intervals) or intervals < 0 or not math.isclose(
        intervals, round(intervals), rel_tol=0, abs_tol=1e-8
    ) or (f_stop > f_start and round(intervals) == 0):
        raise ValueError("frequency_stop must equal frequency_start plus whole frequency steps")
    if layers or (numeric(eps_r, "eps_r"), numeric(mu_r, "mu_r"),
                  numeric(conductivity, "conductivity"), numeric(loss_tangent, "loss_tangent")) != (1, 1, 0, 0):
        raise ValueError("This Lua model builder supports free-space PEC geometry; use a dedicated recipe for material assignments")
    if not geometry_elements:
        raise ValueError("At least one geometry element is required")
    if s_parameters and not ports:
        raise ValueError("S-parameters require at least one port")
    parts = [sol.script_header(f"Parametric model: {model_name}")]
    wire_refs = {}
    geometry_labels = set()

    parts.append(geom.global_parameters(
        frequency_start=frequency_start, frequency_stop=frequency_stop,
        frequency_step=frequency_step, mesh_edge_length=mesh_edge_length,
        wire_radius=wire_radius, eps_r=eps_r, mu_r=mu_r,
        conductivity=conductivity, loss_tangent=loss_tangent))

    for i, element in enumerate(geometry_elements, 1):
        label = element.get("label", f"geometry_{i}")
        if not isinstance(label, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", label) or label in geometry_labels:
            raise ValueError(f"Geometry labels must be unique ASCII identifiers: {label!r}")
        geometry_labels.add(label)
        ref = f"geometry_{i}"
        parts.append(_build_geom_lua(element, ref))
        parts.append(f"{ref}.Label = {geom._lua_value(label)}")
        if element["type"] == "line":
            wire_refs[label] = f"{ref}.Wires[1]"

    port_labels = []
    sources = []
    for i, port in enumerate(ports or [], 1):
        if port.get("type", "wire") != "wire":
            raise ValueError("Only explicitly bound wire ports are supported")
        label = port.get("label", f"port{i}")
        if not isinstance(label, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", label) or label in port_labels:
            raise ValueError(f"Port labels must be unique ASCII identifiers: {label!r}")
        wire_label = port.get("wire_label")
        if not wire_label and len(wire_refs) == 1:
            wire_label = next(iter(wire_refs))
        if wire_label not in wire_refs:
            raise ValueError(f"Port {label!r} requires an existing wire_label")
        location = port.get("location", "End")
        if location not in {"Start", "Middle", "End"}:
            raise ValueError(f"Unsupported wire port location: {location!r}")
        ref = f"wire_port_{i}"
        parts.append(geom.wire_port(ref, wire_refs[wire_label], location))
        parts.append(f"{ref}.Label = {geom._lua_value(label)}")
        port_labels.append(label)
        if i == 1 or "magnitude" in port or "phase" in port:
            magnitude = numeric(port.get("magnitude", 1), "port magnitude")
            phase = numeric(port.get("phase", 0), "port phase")
            if magnitude < 0:
                raise ValueError("Port magnitude must be nonnegative")
            sources.append(sol.voltage_source(ref, magnitude=magnitude, phase=phase))

    # Mesh
    parts.append(_mesh.global_mesh_settings(
        edge_length=str(edge), wire_radius=str(radius), has_wires=bool(wire_refs),
        has_faces=len(wire_refs) < len(geometry_elements)))
    parts.append(_mesh.mesh())

    # Solver + frequency
    parts.append(sol.solver_method(solver))
    parts.append(sol.parallel(enable=parallel_enabled))
    parts.append(sol.frequency(
        start=str(f_start), stop=str(f_stop), num_points=round(intervals) + 1))

    # Excitation
    parts.extend(sources)

    # Requests
    if far_field_3d:
        parts.append(sol.far_field_3d(
            theta_increment=far_field_theta_step, phi_increment=far_field_phi_step))
    if s_parameters:
        parts.append(sol.s_parameter_request(port_labels=port_labels))
    if surface_currents:
        parts.append(sol.surface_currents())
    if near_field_requests:
        for request in near_field_requests:
            parts.append(sol.near_field_cartesian(**request))

    parts.append(sol.run_solver(f"{model_name}.cfx"))
    parts.append(sol.script_footer(views=0))
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Tool: generate_pre_file (.pre -> CLI)
# ---------------------------------------------------------------------------

@mcp.tool()
def generate_pre_file(
    model_name: str = "parametric_model",
    frequency: str = "2e8",
    mesh_edge_length: str = "0.05",
    wire_radius: str = "0.001",
    eps_r: float = 1.0,
    conductivity: str = "0.0",
    solver: str = "MoM",
    far_field: bool = True,
    s_parameters: bool = False,
    geometry_elements: Optional[List[dict]] = None,
    ports: Optional[List[dict]] = None,
) -> str:
    """Build a single-frequency PEC wire/XY-rectangle PREFEKO model.

    Use unique wire_label values and at most one port per wire. Optional
    magnitude/phase values and Start/Middle/End segment selection are applied.
    MoM and MLFMM are supported; other methods and materials fail explicitly.
    """
    return build_pre(
        model_name, frequency, mesh_edge_length, wire_radius, eps_r, conductivity,
        solver, far_field, s_parameters, geometry_elements, ports,
    )


# ---------------------------------------------------------------------------
# Tool: generate_postfeko_script
# ---------------------------------------------------------------------------

@mcp.tool()
def generate_postfeko_script(
    fek_path: str,
    model_name: str,
    export_type: str = "far_field",
    far_field_slices: Optional[List[dict]] = None,
    near_field_index: int = 0,
    output_filename: str = "export.csv",
    screenshot_prefix: str = "feko_view",
    screenshot_frequency_hz: float = 1.0e9,
) -> str:
    """Generate POSTFEKO Lua for data or native screenshot export."""
    if export_type == "far_field":
        return post.postfeko_export_far_field_csv(
            fek_path=fek_path, model_name=model_name, slices=far_field_slices)
    elif export_type == "near_field":
        return post.postfeko_export_near_field_csv(
            fek_path=fek_path, model_name=model_name,
            near_field_index=near_field_index, output_filename=output_filename)
    elif export_type == "screenshots":
        return post.postfeko_export_screenshots(
            fek_path=fek_path,
            output_prefix=screenshot_prefix,
            frequency_hz=screenshot_frequency_hz,
        )
    raise ValueError(f"Unknown export_type: {export_type}")


# ---------------------------------------------------------------------------
# Tool: parse_out_file
# ---------------------------------------------------------------------------

@mcp.tool()
def parse_out_file(file_path: str) -> dict:
    """Parse Feko .out file. Returns S-params, far-fields, errors, runtime."""
    parser = post.ResultParser()
    result = parser.parse_out(file_path)
    def peak(values) -> float | None:
        return max((value for value in (values or []) if value is not None), default=None)

    return {
        "file_path": result.file_path,
        "has_errors": result.has_errors,
        "error_messages": result.error_messages,
        "completed": result.completed,
        "solver_version": result.solver_version,
        "frequencies": result.frequencies,
        "s_parameters": [
            {"freq": sp.frequency, "src": sp.source_port, "load": sp.load_port,
             "re": sp.s_parameter.real, "im": sp.s_parameter.imag,
             "dB": sp.magnitude_db, "configuration": sp.configuration}
            for sp in result.s_parameters[:100]
        ],
        "s_parameters_total": len(result.s_parameters),
        "s_parameters_truncated": len(result.s_parameters) > 100,
        "voltage_probes": [
            {"freq": probe.frequency, "name": probe.name, "configuration": probe.configuration,
             "re_v": probe.voltage.real, "im_v": probe.voltage.imag}
            for probe in result.voltage_probes[:100]
        ],
        "voltage_probes_total": len(result.voltage_probes),
        "voltage_probes_truncated": len(result.voltage_probes) > 100,
        "far_fields_summary": [
            {"freq": ff.frequency, "points": len(ff.theta),
             "gain_max_dBi": peak(ff.gain_total_db),
             "directivity_max_dBi": peak(ff.directivity_total_db),
             "rcs_max_m2": peak(ff.rcs_total_m2),
             "has_complex_fields": bool(ff.e_theta_complex and ff.e_phi_complex)}
            for ff in result.far_fields
        ],
        "peak_memory_mb": result.peak_memory_mb,
        "total_runtime_s": result.total_runtime_s,
    }


# ---------------------------------------------------------------------------
# Tool: parse_mat_file
# ---------------------------------------------------------------------------

@mcp.tool()
def parse_mat_file(file_path: str) -> dict:
    """Parse POSTFEKO-exported .mat ASCII matrix file."""
    r = post.parse_mat(file_path)
    return {
        "file_path": r["file_path"], "header": r["header"],
        "columns": r["columns"], "rows": r["rows"],
        "data_preview": r["data"][:10],
    }


# ---------------------------------------------------------------------------
# Tool: export_results_csv
# ---------------------------------------------------------------------------

@mcp.tool()
def export_results_csv(out_file_path: str, output_dir: str) -> List[str]:
    """Parse .out and export all results to CSV files in output_dir."""
    parser = post.ResultParser()
    result = parser.parse_out(out_file_path)
    return [str(p) for p in post.to_csv(result, output_dir)]


# ---------------------------------------------------------------------------
# Tool: assemble_script
# ---------------------------------------------------------------------------

@mcp.tool()
def assemble_script(fragments: List[str], script_type: str = "cadfeko") -> str:
    """Concatenate Lua/POSTFEKO fragments with header and footer."""
    if script_type == "cadfeko":
        h = ("--[[\nAssembled CADFEKO script\n]]--\n\n"
             "app = cf.GetApplication()\nproject = app:NewProject()\n\n")
        f = "\nproject.Launcher:RunFEKO()\n"
    else:
        h = ("--[[\nAssembled POSTFEKO script\n]]--\n\n"
             "app = pf.GetApplication()\napp:NewProject()\n\n")
        f = "\n"
    return h + "\n\n".join(fragments) + f


# ---------------------------------------------------------------------------
# Tool: get_geometry_help
# ---------------------------------------------------------------------------

@mcp.tool()
def get_geometry_help() -> str:
    """Return geometry element reference for generate_model_script."""
    return """
Geometry element types:
- type: "rectangle"  -> label, corner_x, corner_y, corner_z, width, depth
- type: "line"       -> label, x1, y1, z1, x2, y2, z2
- type: "sphere"     -> label, center_x, center_y, center_z, radius
- type: "cylinder"   -> label, base_x, base_y, base_z, axis_x, axis_y, axis_z, radius
- type: "cuboid"     -> label, corner_x, corner_y, corner_z, width, depth, height
- type: "polygon"    -> label, points: [[x,y,z], ...]

Port types:
- type: "wire"  -> label, wire_label (must match a line element label), location
"""


def main() -> None:
    mcp.run()

if __name__ == "__main__":
    main()
