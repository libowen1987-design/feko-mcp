"""Validate inputs for the native CADFEKO CAN harness recipe."""

import re
from importlib.resources import files
from typing import Literal

from .geometry import _lua_value
from .pre_model import numeric


def generate_can_harness_script(
    model_name: str = "can_harness",
    trunk_length_mm: float = 2000,
    stub_length_mm: float = 200,
    height_mm: float = 50,
    core_radius_mm: float = 0.25,
    insulation_thickness_mm: float = 0.25,
    twist_radius_mm: float = 1.2,
    twist_pitch_mm: float = 25,
    frequency_start_hz: float = 1e6,
    frequency_stop_hz: float = 100e6,
    frequency_points: int = 11,
    receiver_model: Literal["resistive", "rc"] = "rc",
    excitation: Literal["differential", "plane_wave"] = "differential",
    radiate: bool = False,
    source_voltage_v: float = 1.0,
    source_resistance_per_leg_ohm: float = 10.0,
    source_reference_ohm: float = 120.0,
    incident_field_v_per_m: float = 30.0,
    theta_deg: float = 45.0,
    phi_deg: float = 0.0,
    polarisation_deg: float = 0.0,
    solve: bool = False,
) -> str:
    """Return Lua for a 3-node CAN pair over PEC with a midpoint stub.

    The script saves a new CFX and runs PREFEKO. Set solve=true to also run
    the frequency-domain solver when executing the script. Run in an empty
    working folder. Cable and ECU values are illustrative.
    """
    if not re.fullmatch(r"[A-Za-z][A-Za-z_0-9-]*", model_name):
        raise ValueError("model_name must start with an ASCII letter and contain letters, digits, _ or -")
    if receiver_model not in ("resistive", "rc"):
        raise ValueError("receiver_model must be resistive or rc")
    if excitation not in ("differential", "plane_wave"):
        raise ValueError("excitation must be differential or plane_wave")
    if type(frequency_points) is not int or frequency_points < 1:
        raise ValueError("frequency_points must be a positive integer")
    positive = {
        "trunk_length_mm": trunk_length_mm, "stub_length_mm": stub_length_mm,
        "height_mm": height_mm, "core_radius_mm": core_radius_mm,
        "insulation_thickness_mm": insulation_thickness_mm, "twist_radius_mm": twist_radius_mm,
        "twist_pitch_mm": twist_pitch_mm, "frequency_start_hz": frequency_start_hz,
        "frequency_stop_hz": frequency_stop_hz, "source_voltage_v": source_voltage_v,
        "source_resistance_per_leg_ohm": source_resistance_per_leg_ohm,
        "source_reference_ohm": source_reference_ohm, "incident_field_v_per_m": incident_field_v_per_m,
    }
    spec = {name: numeric(value, name, positive=True) for name, value in positive.items()}
    if spec["twist_radius_mm"] <= 2 * (spec["core_radius_mm"] + spec["insulation_thickness_mm"]):
        raise ValueError("twist_radius_mm must exceed 2 * (core_radius_mm + insulation_thickness_mm)")
    start, stop = spec["frequency_start_hz"], spec["frequency_stop_hz"]
    if stop < start or (stop == start) != (frequency_points == 1):
        raise ValueError("Use one point for equal start and stop, or multiple points for an increasing sweep")
    if type(solve) is not bool or type(radiate) is not bool:
        raise ValueError("solve and radiate must be booleans")
    if radiate and excitation != "differential":
        raise ValueError("Radiating mode requires the differential cable source")
    spec.update(
        model_name=model_name, frequency_points=frequency_points, receiver_model=receiver_model,
        excitation=excitation, radiate=radiate, solve=solve, theta_deg=numeric(theta_deg, "theta_deg"),
        phi_deg=numeric(phi_deg, "phi_deg"), polarisation_deg=numeric(polarisation_deg, "polarisation_deg"),
    )
    settings = "\n".join(f"    {name} = {_lua_value(value)}," for name, value in spec.items())
    recipe = files("feko_mcp").joinpath("recipes", "can_harness.lua").read_text(encoding="utf-8")
    return f"local spec = {{\n{settings}\n}}\n\n{recipe}"
