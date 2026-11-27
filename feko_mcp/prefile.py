"""Generate Feko .pre input files for CLI workflow.

Colon-separated format. ALL cards have 5 int (I1-I5) + 8 real (R1-R8)
parameters. Card name in cols 1-2, colon in col 3.
Workflow: prefeko model.pre -> model.fek -> runfeko model.fek -> model.out
"""


def _fmt(v: float) -> str:
    """Format number for PRE card. Avoids scientific notation issues."""
    if v == int(v) and abs(v) < 1e8:
        return str(int(v))
    return f"{v:.16E}"


# ---------------------------------------------------------------------------
# Card format: 5 int params + 8 real params, all colon-separated
# ---------------------------------------------------------------------------

def _card(name: str, ints: list[str], reals: list[str]) -> str:
    """Build a colon-separated card string.

    ints: exactly 5 string entries (use "" for empty)
    reals: exactly 8 string entries (use "" for empty)
    """
    assert len(ints) == 5 and len(reals) == 8
    all_fields = [name] + ints + reals
    return ": ".join(all_fields)


# ---------------------------------------------------------------------------
# Point definition
# ---------------------------------------------------------------------------

def dp_card(name: str, x: float, y: float, z: float) -> str:
    return _card("DP",
        [name, "", "", "", ""],
        [_fmt(x), _fmt(y), _fmt(z), "", "", "", "", ""])


# ---------------------------------------------------------------------------
# Geometry cards
# ---------------------------------------------------------------------------

def ip_card(
    wire_radius: float = 0.001,
    tri_edge: float = 0.05,
    seg_len: float = 0.05,
    cuboid_edge: float = 0.05,
    tetra_edge: float = 0.05,
) -> str:
    return _card("IP",
        ["", "", "", "", ""],
        [_fmt(wire_radius), _fmt(tri_edge), _fmt(seg_len),
         _fmt(cuboid_edge), _fmt(tetra_edge), "", "", ""])


def bl_card(start_point: str, end_point: str) -> str:
    return _card("BL",
        [start_point, end_point, "", "", ""],
        ["", "", "", "", "", "", "", ""])


def bp_card(
    corner_x: float, corner_y: float, corner_z: float,
    width: float, depth: float,
    mesh_size: float = 0.05,
    dielectric_label: int = 0,
) -> str:
    return _card("BP",
        [str(label_num := 1), "", "", "", ""],
        [_fmt(corner_x), _fmt(corner_y), _fmt(corner_z),
         _fmt(width), "0", "0", "0", _fmt(depth)])


def la_card(label: int) -> str:
    """LA — Label. Sets current geometry label for subsequent cards."""
    return _card("LA",
        [str(label), "", "", "", ""],
        ["", "", "", "", "", "", "", ""])


# ---------------------------------------------------------------------------
# Dielectric
# ---------------------------------------------------------------------------

def di_card(
    label: int,
    eps_r: float = 4.4,
    mu_r: float = 1.0,
    conductivity: float = 0.0,
    loss_tangent: float = 0.0,
) -> str:
    return _card("DI",
        [str(label), "", "", "", ""],
        [_fmt(eps_r), _fmt(mu_r), _fmt(conductivity), _fmt(loss_tangent),
         "", "", "", ""])


# ---------------------------------------------------------------------------
# Control cards
# ---------------------------------------------------------------------------

def fr_card(frequency_hz: float) -> str:
    """Single frequency."""
    return _card("FR",
        ["1", "1", "0", "", ""],
        [_fmt(frequency_hz), "", "", "", "", "", "", ""])


def a1_card(
    source_type: int = 0,
    segment_label: int = 1,
    orientation: int = 1,
    magnitude: float = 1.0,
    phase: float = 0.0,
) -> str:
    """A1 — Voltage source on wire segment."""
    return _card("A1",
        [str(source_type), str(segment_label), str(orientation), "", ""],
        [_fmt(magnitude), _fmt(phase), "", "", "", "", "", ""])


def ff_card(
    label: int = 1,
    n_theta: int = 37,
    n_phi: int = 73,
    theta_start: float = 0.0,
    phi_start: float = 0.0,
    theta_step: float = 5.0,
    phi_step: float = 5.0,
) -> str:
    """FF — Far-field 3D pattern request."""
    return _card("FF",
        [str(label), str(n_theta), str(n_phi), "", ""],
        [_fmt(theta_start), _fmt(phi_start),
         _fmt(theta_step), _fmt(phi_step), "", "", "", ""])


def sp_card(label: str = "**") -> str:
    return _card("SP",
        [label, "", "", "", ""],
        ["", "", "", "", "", "", "", ""])


# ---------------------------------------------------------------------------
# Markers
# ---------------------------------------------------------------------------

def eg_card() -> str:
    return "EG"


def en_card() -> str:
    return "EN"


def comment(text: str) -> str:
    return f"** {text}"
