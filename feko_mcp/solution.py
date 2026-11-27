"""Solver configuration Lua generation for Altair Feko CADFEKO.

Generates Lua API calls for: solver selection, frequency sweep,
excitation sources, far-field/near-field/S-parameter requests.
"""

from __future__ import annotations

from .geometry import _lua_value
from .pre_model import numeric

# ---------------------------------------------------------------------------
# Solver selection
# ---------------------------------------------------------------------------
def solver_method(method: str = "MoM") -> str:
    """Set the model-wide MLFMM override on a new CADFEKO project."""
    method = method.strip().upper()
    if method not in {"MOM", "MLFMM"}:
        raise ValueError("Lua model solver must be MoM or MLFMM")
    if method == "MOM":
        return "-- Use the default MoM solver for this PEC model."
    return (
        "project.Contents.SolutionSettings.SolverSettings.MLFMMACASettings"
        ".ModelSolutionSolveType = cf.Enums.ModelSolutionSolveTypeEnum.MLFMM"
    )


def parallel(enable: bool = True, num_processes: int | None = None) -> str:
    """Configure parallel solver execution."""
    lines = [
        f"app.Launcher.Settings.FEKO.Parallel.Enabled = {str(enable).lower()}"
    ]
    if num_processes is not None:
        lines.append(
            f"app.Launcher.Settings.FEKO.Parallel.ProcessCount = {num_processes}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Frequency
# ---------------------------------------------------------------------------


def frequency(
    *,
    start: str = "1e8",
    stop: str = "1e9",
    num_points: int = 41,
    config_index: int = 0,
) -> str:
    """Set frequency sweep (LinearSpacedDiscrete).

    Uses Feko 2022.2 verified API from macro recording.
    Key: NumberOfDiscreteValues, not Export.NumberOfSamples.
    RangeType enum: cf.Enums.FrequencyRangeTypeEnum.LinearSpacedDiscrete
    """
    idx = config_index + 1
    target = ("project.Contents.SolutionConfigurations.GlobalFrequency" if idx == 1
              else f"project.Contents.SolutionConfigurations[{idx}].Frequency")
    try:
        single = float(start) == float(stop)
    except (TypeError, ValueError):
        single = False
    if single:
        return (
            f"local frequency = {target}\n"
            f"local fp = frequency:GetProperties()\n"
            f"fp.RangeType = cf.Enums.FrequencyRangeTypeEnum.Single\n"
            f'fp.Start = "{start}"\n'
            f"frequency:SetProperties(fp)"
        )
    return (
        f"local frequency = {target}\n"
        f"local fp = frequency:GetProperties()\n"
        f"fp.RangeType = cf.Enums.FrequencyRangeTypeEnum.LinearSpacedDiscrete\n"
        f'fp.Start = "{start}"\n'
        f'fp.End = "{stop}"\n'
        f'fp.NumberOfDiscreteValues = "{num_points}"\n'
        f"frequency:SetProperties(fp)"
    )


# ---------------------------------------------------------------------------
# Excitation sources
# ---------------------------------------------------------------------------


def voltage_source(
    port_label: str,
    *,
    magnitude: float = 1.0,
    phase: float = 0.0,
    config_index: int = 0,
) -> str:
    """Add a voltage source excitation to a port."""
    idx = config_index + 1
    target = ("project.Contents.SolutionConfigurations.GlobalSources" if idx == 1
              else f"project.Contents.SolutionConfigurations[{idx}].Sources")
    return f"""local source = {target}:AddVoltageSource({port_label})
source.Magnitude = {magnitude}
source.Phase = {phase} """


def plane_wave(
    *,
    theta: float = 0.0,
    phi: float = 0.0,
    polarisation_angle: float = 0.0,
    magnitude: float = 1.0,
    config_index: int = 0,
) -> str:
    """Add a plane wave excitation."""
    idx = config_index + 1
    return f"""config = project.SolutionConfigurations[{idx}]
pw = config.Sources:AddPlaneWave()
pw.Start.Theta = {theta}
pw.Start.Phi = {phi}
pw.PolarisationAngle = {polarisation_angle}
pw.Magnitude = {magnitude} """


# ---------------------------------------------------------------------------
# Far-field requests
# ---------------------------------------------------------------------------


def far_field_3d(
    *,
    label: str = "FarField3D",
    theta_start: str = "0",
    theta_end: str = "180",
    theta_increment: str = "2",
    phi_start: str = "0",
    phi_end: str = "360",
    phi_increment: str = "2",
    config_index: int = 0,
) -> str:
    """Request a 3D far-field pattern.

    Maps to the CADFEKO FarFieldCollection Add method.
    """
    idx = config_index + 1
    theta, phi = (numeric(angle, "far-field increment", positive=True)
                  for angle in (theta_increment, phi_increment))
    return f"""local config = project.Contents.SolutionConfigurations:Items()[{idx}]
local ff = config.FarFields:Add({float(theta_start)}, {float(phi_start)}, {float(theta_end)}, {float(phi_end)}, {theta}, {phi})
ff.Label = {_lua_value(label)}"""


def far_field_vertical_cut(
    *,
    label: str = "FarFieldVerticalCut",
    theta_start: str = "-180",
    theta_end: str = "180",
    theta_increment: str = "1",
    phi: float = 0.0,
    config_index: int = 0,
) -> str:
    """Request a single vertical far-field cut at a fixed phi angle."""
    idx = config_index + 1
    return f"""config = project.SolutionConfigurations[{idx}]
ff = config.FarFields:Add3DPattern()
ff.Label = "{label}"
props = ff:GetProperties()
props.Theta.Start = "{theta_start}"
props.Theta.End = "{theta_end}"
props.Theta.Increment = "{theta_increment}"
props.Phi.Start = "{phi}"
props.Phi.End = "{phi}"
ff:SetProperties(props) """


# ---------------------------------------------------------------------------
# Near-field requests
# ---------------------------------------------------------------------------


def near_field_cartesian(
    *,
    label: str = "NearField",
    x_start: float,
    x_end: float,
    x_increment: str = "0.01",
    y_start: float = 0.0,
    y_end: float = 0.0,
    y_increment: str = "0.01",
    z_start: float = 0.0,
    z_end: float = 0.0,
    z_increment: str = "0.01",
    config_index: int = 0,
    request_e_field: bool = True,
    request_h_field: bool = False,
) -> str:
    """Request a Cartesian near-field grid."""
    idx = config_index + 1
    def _count(start: float, end: float, increment: str) -> int:
        step = numeric(increment, "near-field increment", positive=True)
        if abs(end - start) < 1e-15:
            return 1
        return max(2, int(round(abs(end - start) / step)) + 1)

    x_start, y_start, z_start, x_end, y_end, z_end = (
        numeric(value, "near-field coordinate")
        for value in (x_start, y_start, z_start, x_end, y_end, z_end)
    )
    num_x = _count(x_start, x_end, x_increment)
    num_y = _count(y_start, y_end, y_increment)
    num_z = _count(z_start, z_end, z_increment)
    lines = [
        f"local config = project.Contents.SolutionConfigurations:Items()[{idx}]",
        f'local nearfield = config.NearFields:AddCartesian({x_start}, {y_start}, {z_start}, {x_end}, {y_end}, {z_end}, {num_x}, {num_y}, {num_z})',
        f'nearfield.Label = {_lua_value(label)}',
    ]
    lines.append(
        f"nearfield.Advanced.CalculateElectricFields = {str(request_e_field).lower()}"
    )
    lines.append(
        f"nearfield.Advanced.CalculateMagneticFields = {str(request_h_field).lower()}"
    )
    return "\n".join(lines)


def near_field_spherical(
    *,
    label: str = "NearFieldSpherical",
    radius: float,
    theta_start: str = "0",
    theta_end: str = "180",
    theta_increment: str = "2",
    phi_start: str = "0",
    phi_end: str = "360",
    phi_increment: str = "2",
    config_index: int = 0,
) -> str:
    """Request a spherical near-field surface."""
    idx = config_index + 1
    return f"""config = project.SolutionConfigurations[{idx}]
nearfield = config.NearFields:AddSpherical()
nearfield.Label = "{label}"
nearfield.Radius = {radius}
nearfield.Theta.Start = "{theta_start}"
nearfield.Theta.End = "{theta_end}"
nearfield.Theta.Increment = "{theta_increment}"
nearfield.Phi.Start = "{phi_start}"
nearfield.Phi.End = "{phi_end}"
nearfield.Phi.Increment = "{phi_increment}" """


# ---------------------------------------------------------------------------
# S-parameters
# ---------------------------------------------------------------------------


def s_parameter_request(
    *,
    label: str = "SParameter1",
    port_labels: list[str] | None = None,
) -> str:
    """Create a dedicated S-parameter configuration from CADFEKO ports."""
    if not port_labels:
        raise ValueError("S-parameters require at least one port")
    port_refs = ", ".join(f'project.Contents.Ports[{_lua_value(p)}]' for p in port_labels)
    return (
        f"-- S-parameter request ({len(port_labels)} ports)\n"
        f"local spConfig = project.Contents.SolutionConfigurations:"
        f"AddMultiportSParameter({{{port_refs}}})\n"
        f"spConfig.Label = {_lua_value(label)}"
    )


# ---------------------------------------------------------------------------
# Currents / surface currents request
# ---------------------------------------------------------------------------


def surface_currents(
    *,
    label: str = "SurfaceCurrents",
    config_index: int = 0,
) -> str:
    """Request surface currents calculation."""
    idx = config_index + 1
    return f"""local config = project.Contents.SolutionConfigurations:Items()[{idx}]
local curr = config.Currents:Add()
curr.Label = {_lua_value(label)}"""


# ---------------------------------------------------------------------------
# Solver execution
# ---------------------------------------------------------------------------


def run_solver(save_path: str | None = None) -> str:
    """Save the project and run the Feko solver."""
    lines = []
    if save_path:
        lines.append(f'app:SaveAs({_lua_value(save_path)})')
    lines.extend(["local result = app.Launcher:RunFEKO()",
                  'assert(result.Succeeded, "FEKO solver failed. Check the generated solver output.")'])
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Assembly helpers
# ---------------------------------------------------------------------------


def script_header(description: str = "") -> str:
    """Generate the CADFEKO script header."""
    comments = "\n".join(f"-- {line}" for line in (description or "Auto-generated parametric Feko model").splitlines())
    return f"""{comments}
-- Generated by feko-mcp MCP server

app = cf.Application.GetInstance()
project = app:NewProject()
"""


def script_footer(views: int = 1) -> str:
    """Zoom to extents and finish."""
    if views > 0:
        zoom = "\n".join(
            f"app.Views[{i}]:ZoomToExtents()" for i in range(1, views + 1)
        )
    else:
        zoom = ""
    return zoom + "\n-- End of generated script\n"
