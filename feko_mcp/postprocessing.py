"""Post-processing module for Altair Feko simulation results.

Parses .out (ASCII output) and .mat (ASCII matrix export) files,
detects solver errors, and exports structured data as dicts and CSV.

Also generates POSTFEKO Lua scripts for automated export of
far-field/near-field slices to CSV.
"""

import csv
import io
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Data classes for results
# ---------------------------------------------------------------------------


@dataclass
class SParameterResult:
    """Single S-parameter value."""

    frequency: float
    s_parameter: complex
    source_port: int
    load_port: int
    unit: str = ""
    configuration: str | None = None

    @property
    def magnitude_db(self) -> float:
        mag = abs(self.s_parameter)
        if mag <= 0:
            return -999.0
        return 20.0 * math.log10(mag)


@dataclass
class VoltageProbeResult:
    frequency: float
    name: str
    voltage: complex
    configuration: str | None


@dataclass
class FarFieldResult:
    """Far-field pattern data."""

    frequency: float
    theta: list[float] = field(default_factory=list)
    phi: list[float] = field(default_factory=list)
    gain_total_db: list[float | None] = field(default_factory=list)
    e_theta_magnitude: list[float] = field(default_factory=list)
    e_phi_magnitude: list[float] = field(default_factory=list)
    e_total_magnitude: list[float] = field(default_factory=list)
    gain_theta_db: list[float] | None = None
    gain_phi_db: list[float] | None = None
    directivity_total_db: list[float | None] | None = None
    axial_ratio: list[float] | None = None
    rcs_total_m2: list[float | None] = field(default_factory=list)
    e_theta_complex: list[complex] = field(default_factory=list)
    e_phi_complex: list[complex] = field(default_factory=list)

    def to_csv_rows(self) -> list[dict]:
        rows = []
        n = len(self.theta)
        for i in range(n):
            et = self.e_theta_complex[i] if i < len(self.e_theta_complex) else None
            ep = self.e_phi_complex[i] if i < len(self.e_phi_complex) else None
            row = {
                "Frequency[Hz]": self.frequency,
                "Theta[deg]": self.theta[i] if i < len(self.theta) else None,
                "Phi[deg]": self.phi[i] if i < len(self.phi) else None,
                "Gain_Total[dBi]": self.gain_total_db[i] if i < len(self.gain_total_db) else None,
                "Directivity_Total[dBi]": self.directivity_total_db[i] if self.directivity_total_db else None,
                "RCS_Total[m^2]": self.rcs_total_m2[i] if self.rcs_total_m2 else None,
                "Re(E_theta)[V]": et.real if et is not None else None,
                "Im(E_theta)[V]": et.imag if et is not None else None,
                "Re(E_phi)[V]": ep.real if ep is not None else None,
                "Im(E_phi)[V]": ep.imag if ep is not None else None,
                "|E_theta|[V/m_at_1m]": self.e_theta_magnitude[i] if i < len(self.e_theta_magnitude) else None,
                "|E_phi|[V/m_at_1m]": self.e_phi_magnitude[i] if i < len(self.e_phi_magnitude) else None,
                "|E_total|[V/m_at_1m]": self.e_total_magnitude[i] if i < len(self.e_total_magnitude) else None,
            }
            rows.append(row)
        return rows


@dataclass
class NearFieldResult:
    """Near-field data at grid points."""

    frequency: float
    x: list[float] = field(default_factory=list)
    y: list[float] = field(default_factory=list)
    z: list[float] = field(default_factory=list)
    e_field_x: list[complex] | None = None
    e_field_y: list[complex] | None = None
    e_field_z: list[complex] | None = None
    e_field_magnitude: list[float] | None = None
    h_field_x: list[complex] | None = None
    h_field_y: list[complex] | None = None
    h_field_z: list[complex] | None = None

    def to_csv_rows(self) -> list[dict]:
        rows = []
        n = len(self.x)
        for i in range(n):
            row = {
                "Frequency[Hz]": self.frequency,
                "X[m]": self.x[i],
                "Y[m]": self.y[i],
                "Z[m]": self.z[i],
            }
            if self.e_field_magnitude:
                row["|E|[V/m]"] = self.e_field_magnitude[i]
            if self.e_field_x:
                row["Ex_Re"] = self.e_field_x[i].real
                row["Ex_Im"] = self.e_field_x[i].imag
            if self.e_field_y:
                row["Ey_Re"] = self.e_field_y[i].real
                row["Ey_Im"] = self.e_field_y[i].imag
            if self.e_field_z:
                row["Ez_Re"] = self.e_field_z[i].real
                row["Ez_Im"] = self.e_field_z[i].imag
            rows.append(row)
        return rows


@dataclass
class ShieldingEffectiveness:
    """Shielding effectiveness result."""

    frequency: list[float] = field(default_factory=list)
    se_db: list[float] = field(default_factory=list)
    description: str = ""

    def to_csv_rows(self) -> list[dict]:
        return [
            {"Frequency[Hz]": f, "SE[dB]": s}
            for f, s in zip(self.frequency, self.se_db)
        ]


@dataclass
class ParsedOutput:
    """Container for all parsed results from a .out file."""

    file_path: str
    has_errors: bool = False
    error_messages: list[str] = field(default_factory=list)
    frequencies: list[float] = field(default_factory=list)
    s_parameters: list[SParameterResult] = field(default_factory=list)
    far_fields: list[FarFieldResult] = field(default_factory=list)
    near_fields: list[NearFieldResult] = field(default_factory=list)
    shielding_effectiveness: list[ShieldingEffectiveness] = field(default_factory=list)
    peak_memory_mb: float | None = None
    total_runtime_s: float | None = None
    completed: bool = False
    solver_version: str | None = None
    voltage_probes: list[VoltageProbeResult] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Error detection
# ---------------------------------------------------------------------------

_NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[Ee][-+]?\d+)?"
_FREQ = re.compile(rf"\bFREQ\s*=\s*({_NUMBER})", re.IGNORECASE)
_ERROR_PATTERNS = [
    re.compile(r"^\s*ERROR(?:\s+\d+|\s*:|\s*$)", re.IGNORECASE),
    re.compile(r"ABNORMAL\s+TERMINATION", re.IGNORECASE),
    re.compile(r"^\s*FATAL\b", re.IGNORECASE),
    re.compile(r"SEGMENTATION\s+FAULT", re.IGNORECASE),
    re.compile(r"RUN\s+TIME\s+ERROR", re.IGNORECASE),
    re.compile(r"NOT\s+ENOUGH\s+MEMORY", re.IGNORECASE),
]

_SECTION_HEADERS = [
    re.compile(r"^\s*VALUES\s+OF\s+THE\s+S[-\s]*PARAMETERS", re.IGNORECASE),
    re.compile(r"^\s*FAR\s+FIELD", re.IGNORECASE),
    re.compile(r"^\s*NEAR\s+FIELD", re.IGNORECASE),
    re.compile(r"^\s*ELECTRIC\s+FIELD", re.IGNORECASE),
    re.compile(r"^\s*MAGNETIC\s+FIELD", re.IGNORECASE),
    re.compile(r"^\s*FREQUENCY", re.IGNORECASE),
    re.compile(r"^\s*PEAK\s+MEMORY", re.IGNORECASE),
    re.compile(r"^\s*TOTAL\s+RUN\s*TIME", re.IGNORECASE),
    re.compile(r"^\s*SHIELDING\s+EFFECTIVENESS", re.IGNORECASE),
]

_CONFIGURATION = re.compile(r"^\s*CONFIGURATION:\s*(\S.*?)\s*$", re.IGNORECASE)
_VOLTAGE_PROBE = re.compile(
    rf"^\s*([^|]+?)\s*\|\s*({_NUMBER})\s+({_NUMBER})\s*\|\s*Voltage probe\s*$",
    re.IGNORECASE,
)


def detect_errors(out_content: str) -> list[str]:
    """Scan .out content for error markers. Returns list of error lines found."""
    errors = []
    for line in out_content.splitlines():
        # Normal timing sections contain phrases such as "error estimates".
        # They are not solver errors and must not fail an otherwise valid run.
        if re.search(r"calculation\s+of\s+error\s+estimates", line, re.IGNORECASE):
            continue
        for pattern in _ERROR_PATTERNS:
            if pattern.search(line):
                errors.append(line.strip())
                break
    return errors


# ---------------------------------------------------------------------------
# .out file parser
# ---------------------------------------------------------------------------


class ResultParser:
    """Stateless parser for Feko ASCII result files.

    Usage:
        parser = ResultParser()
        result = parser.parse_out("simulation.out")
        if result.has_errors:
            print(result.error_messages)
        for sp in result.s_parameters:
            print(f"S{sp.source_port}{sp.load_port}: {sp.magnitude_db:.2f} dB")
    """

    def parse_out(self, file_path: str | Path) -> ParsedOutput:
        """Parse a Feko .out ASCII output file.

        Returns a ParsedOutput with all extracted data.
        """
        path = Path(file_path)
        content = path.read_text(encoding="utf-8", errors="replace")

        result = ParsedOutput(file_path=str(path))

        # Detect errors first
        result.error_messages = detect_errors(content)
        result.has_errors = len(result.error_messages) > 0
        result.completed = bool(re.search(r"^\s*Finished:", content, re.IGNORECASE | re.MULTILINE))
        version = re.search(r"Altair Feko\s*-\s*Solver(?:\s*\([^)]+\))?\s+Version\s+(\S+)", content, re.I)
        result.solver_version = version[1] if version else None

        # Parse S-parameters
        result.s_parameters = self._parse_s_parameters(content)
        result.voltage_probes = self._parse_voltage_probes(content)

        # Parse frequencies
        result.frequencies = self._parse_frequencies(content)

        # Parse far fields
        result.far_fields = self._parse_far_fields(content)

        # Parse near fields
        result.near_fields = self._parse_near_fields(content)

        # Parse runtime / memory
        result.peak_memory_mb, result.total_runtime_s = self._parse_runtime(content)

        return result

    # ---- S-parameters ----------------------------------------------------

    def _parse_s_parameters(self, content: str) -> list[SParameterResult]:
        """Extract S-parameters from .out file."""
        results = []
        current_freq = 0.0
        configuration = None
        for line in content.splitlines():
            config_match = _CONFIGURATION.match(line)
            if config_match:
                configuration = config_match[1]
                continue
            freq_match = _FREQ.search(line)
            if freq_match:
                current_freq = float(freq_match.group(1))
                continue
            sp_match = re.match(
                rf"^\s*S\s+(\d+)\s+(\d+)\s+({_NUMBER})\s+({_NUMBER})(?:\s|$)",
                line,
            )
            if sp_match:
                results.append(SParameterResult(
                    frequency=current_freq,
                    s_parameter=complex(float(sp_match.group(3)), float(sp_match.group(4))),
                    # FEKO's table orders sink first, source second (S_sink,source).
                    source_port=int(sp_match.group(2)),
                    load_port=int(sp_match.group(1)),
                    configuration=configuration,
                ))

        return results

    def _parse_voltage_probes(self, content: str) -> list[VoltageProbeResult]:
        """Read complex voltage rows from the FEKO SPICE probe tables."""
        frequency = None
        configuration = None
        probes = []
        for line in content.splitlines():
            config_match = _CONFIGURATION.match(line)
            if config_match:
                configuration = config_match[1]
            freq_match = _FREQ.search(line)
            if freq_match:
                frequency = float(freq_match[1])
            match = _VOLTAGE_PROBE.match(line)
            if match and frequency is not None:
                probes.append(VoltageProbeResult(
                    frequency, match[1].strip(), complex(float(match[2]), float(match[3])),
                    configuration,
                ))
        return probes

    # ---- Frequencies -----------------------------------------------------

    def _parse_frequencies(self, content: str) -> list[float]:
        """Extract frequency list from .out file."""
        freqs = []
        for line in content.splitlines():
            m = _FREQ.search(line)
            if m:
                f = float(m.group(1))
                if f not in freqs:
                    freqs.append(f)
        return sorted(freqs)

    # ---- Far fields ------------------------------------------------------

    def _parse_far_fields(self, content: str) -> list[FarFieldResult]:
        results: list[FarFieldResult] = []
        frequency = 0.0
        current = None
        reading_rows = False
        quantity = None
        for line in content.splitlines():
            match = _FREQ.search(line)
            if match:
                frequency = float(match[1])
            if re.search(r"VALUES\s+OF\s+THE\s+SCATTERED\s+ELECTRIC\s+FIELD\s+STRENGTH\s+IN\s+THE\s+FAR\s+FIELD", line, re.I):
                current = FarFieldResult(frequency=frequency)
                quantity, reading_rows = None, False
                continue
            if current is None:
                continue
            if not reading_rows:
                if re.search(r"scattering\s+cross\s+section", line, re.I):
                    quantity = "rcs"
                elif re.search(r"directivity\s+in\s+dB", line, re.I):
                    quantity = "directivity"
                elif re.search(r"gain\s+in\s+dB", line, re.I):
                    quantity = "gain"
                if re.match(r"^\s*THETA\s+PHI\s+magn\.", line, re.I):
                    reading_rows = True
                continue
            columns = line.split()
            try:
                theta, phi, et, phase_t, ep, phase_p = map(float, columns[:6])
            except ValueError:
                if current.theta or columns:
                    current = None
                continue
            if not all(math.isfinite(v) for v in (theta,phi,et,phase_t,ep,phase_p)):
                continue
            if not current.theta:
                results.append(current)
            current.theta.append(theta)
            current.phi.append(phi)
            current.e_theta_magnitude.append(et)
            current.e_phi_magnitude.append(ep)
            current.e_total_magnitude.append(math.hypot(et, ep))
            for magnitude, phase, dest in (
                (et, phase_t, current.e_theta_complex), (ep, phase_p, current.e_phi_complex),
            ):
                angle = math.radians(phase)
                dest.append(magnitude * complex(math.cos(angle), math.sin(angle)))
            if quantity is not None:
                index = 6 if quantity == "rcs" else 8
                try:
                    value = float(columns[index])
                except (IndexError, ValueError):
                    value = None
                if value is not None and not math.isfinite(value):
                    value = None
                if quantity == "rcs":
                    current.rcs_total_m2.append(value)
                elif quantity == "directivity":
                    if current.directivity_total_db is None:
                        current.directivity_total_db = []
                    current.directivity_total_db.append(value)
                else:
                    current.gain_total_db.append(value)
        return results


    # ---- Near fields -----------------------------------------------------

    def _parse_near_fields(self, content: str) -> list[NearFieldResult]:
        results = []
        in_nf = False
        current = None
        data_rows = []

        for line in content.splitlines():
            if re.search(r"NEAR\s+FIELD", line, re.IGNORECASE) and re.search(
                r"VALUES", line, re.IGNORECASE
            ):
                if current is not None and data_rows:
                    current = self._finalize_nf(current, data_rows)
                    results.append(current)
                current = NearFieldResult(frequency=0.0)
                data_rows = []
                in_nf = True
                continue

            if in_nf and re.match(r"^\s*$", line):
                if current is not None and data_rows:
                    current = self._finalize_nf(current, data_rows)
                    results.append(current)
                    current = None
                    data_rows = []
                in_nf = False
                continue

            if in_nf:
                freq_match = re.search(
                    r"FREQ\S*\s*=\s*([\d\.\+\-Ee]+)", line, re.IGNORECASE
                )
                if freq_match and current is not None:
                    current.frequency = float(freq_match.group(1))
                columns = line.strip().split()
                if len(columns) >= 3:
                    try:
                        _ = float(columns[0])
                        data_rows.append([float(c) for c in columns])
                    except ValueError:
                        pass

        if current is not None and data_rows:
            current = self._finalize_nf(current, data_rows)
            results.append(current)

        return results

    def _finalize_nf(
        self, nf: NearFieldResult, rows: list[list[float]]
    ) -> NearFieldResult:
        for row in rows:
            if len(row) >= 1:
                nf.x.append(row[0])
            if len(row) >= 2:
                nf.y.append(row[1])
            if len(row) >= 3:
                nf.z.append(row[2])
        return nf

    # ---- Runtime / memory ------------------------------------------------

    def _parse_runtime(self, content: str) -> tuple[float | None, float | None]:
        peak_mem = None
        for match in re.finditer(
            rf"^\s*Peak\s+memory(?:\s+usage\s+during\s+the\s+whole\s+solution)?\s*:\s*({_NUMBER})\s*([KMG]?(?:Byte|B))",
            content, re.I | re.M,
        ):
            unit = match[2][0].upper()
            peak_mem = float(match[1]) * {"G":1024.0, "M":1.0, "K":1/1024.0, "B":1/1048576.0}[unit]
        time_rows = list(re.finditer(rf"^\s*total\s+times:\s*({_NUMBER})\s+({_NUMBER})", content, re.I | re.M))
        if time_rows:
            runtime = float(time_rows[-1][2])
        else:
            fallback = re.search(rf"^\s*TOTAL\s+RUN\s*TIME\s*[=:]?\s*({_NUMBER})", content, re.I | re.M)
            runtime = float(fallback[1]) if fallback else None
        return peak_mem, runtime


# ---------------------------------------------------------------------------
# .mat ASCII matrix parser
# ---------------------------------------------------------------------------


def parse_mat(file_path: str | Path) -> dict[str, Any]:
    """Parse a POSTFEKO-exported .mat ASCII matrix file.

    Returns dict with keys: header, labels, data (list of rows).
    """
    path = Path(file_path)
    content = path.read_text(encoding="utf-8", errors="replace")

    lines = content.strip().splitlines()
    header_lines = []
    data_start = 0
    for i, line in enumerate(lines):
        if re.match(r"^\s*[\d\.\+\-Ee]", line):
            data_start = i
            break
        header_lines.append(line.strip())

    data = []
    for line in lines[data_start:]:
        values = line.strip().split()
        if values:
            try:
                data.append([float(v) for v in values])
            except ValueError:
                pass

    return {
        "file_path": str(path),
        "header": header_lines,
        "columns": len(data[0]) if data else 0,
        "rows": len(data),
        "data": data,
    }


# ---------------------------------------------------------------------------
# POSTFEKO Lua script generation for CSV export
# ---------------------------------------------------------------------------


def postfeko_export_far_field_csv(
    fek_path: str,
    model_name: str,
    far_field_index: int = 0,
    config_index: int = 0,
    slices: list[dict] | None = None,
) -> str:
    """Generate a POSTFEKO Lua script that exports far-field CSV data.

    slices: list of {"phi": angle, "filename": "output.csv"}
    """
    cidx = config_index + 1
    ffidx = far_field_index + 1
    slices = slices or [{"phi": 0, "filename": "farfield_phi0.csv"}]

    lines = [
        "-- Auto-generated POSTFEKO export script",
        "app = pf.GetApplication()",
        'app:NewProject()',
        f'app:OpenFile("{fek_path}")',
        "",
        f"ffData = app.Models[{_lua(model_name)}].Configurations[{cidx}].FarFields[{ffidx}]",
    ]

    for sl in slices:
        phi = sl["phi"]
        fname = sl["filename"]
        lines.append(f"""
-- Export far-field cut at phi = {phi} deg
cartGraph = app.CartesianGraphs:Add()
trace = cartGraph.Traces:Add(ffData)
trace.IndependentAxis = "theta"
trace.Quantity.ValuesScaledToDB = true
trace:SetFixedAxisValue("phi", {phi}, "deg")
cartGraph:ExportData("{fname}") """)

    lines.append('pf.Form.Info("Export complete", "CSV files exported.")')
    return "\n".join(lines)


def postfeko_export_near_field_csv(
    fek_path: str,
    model_name: str,
    near_field_index: int = 0,
    config_index: int = 0,
    output_filename: str = "nearfield.csv",
) -> str:
    """Generate POSTFEKO Lua to export near-field data as CSV."""
    cidx = config_index + 1
    nfidx = near_field_index + 1

    return f"""-- Auto-generated POSTFEKO near-field export script
app = pf.GetApplication()
app:NewProject()
app:OpenFile("{fek_path}")

nfData = app.Models[{_lua(model_name)}].Configurations[{cidx}].NearFields[{nfidx}]

-- Export near-field data
cartGraph = app.CartesianGraphs:Add()
trace = cartGraph.Traces:Add(nfData)
cartGraph:ExportData("{output_filename}")
pf.Form.Info("Export complete", "Near-field CSV exported.") """


def postfeko_export_screenshots(
    fek_path: str,
    output_prefix: str,
    frequency_hz: float,
    width: int = 1600,
    height: int = 1200,
) -> str:
    """Generate POSTFEKO Lua for traceable model and far-field screenshots.

    The first image is the native model/mesh view created when the .fek model
    opens.  The second adds the first far-field request at the requested
    frequency.  Both are exported directly by POSTFEKO rather than redrawn.
    """
    return f"""-- Auto-generated POSTFEKO screenshot export script
app = pf.GetApplication()
app:NewProject()
app:OpenFile([[{fek_path}]])

view = app.Views[1]
view.WindowTitle = "FEKO equivalent PCB current-path model and mesh"
view.Axes.MainVisible = false
view.Axes.MiniVisible = false
view:SetViewDirection(pf.Enums.ViewDirectionEnum.Isometric)
view.MeshRendering.Wires.Segments.LinesVisible = true
view.MeshRendering.Wires.Segments.SurfacesVisible = true
view.MeshRendering.Wires.Segments.VerticesVisible = true
view.MeshRendering.Wires.Segments.Radius = 6
view:ZoomToExtents()
view:ExportImage([[{output_prefix}_model_mesh]], "png", {width}, {height})
view:SetViewDirection(pf.Enums.ViewDirectionEnum.Top)
view:ZoomToExtents()
view:ExportImage([[{output_prefix}_model_top]], "png", {width}, {height})

ffData = app.Models[1].Configurations[1].FarFields[1]
ffPlot = view.Plots:Add(ffData)
ffPlot.PlotType = "3D Surface"
ffPlot:SetFixedAxisValue("Frequency", {frequency_hz}, "Hz")
view.WindowTitle = "FEKO solved three-dimensional far field"
view.Axes.MainVisible = false
view.Axes.MiniVisible = false
view:SetViewDirection(pf.Enums.ViewDirectionEnum.Isometric)
view:ZoomToExtents()
view:ExportImage([[{output_prefix}_far_field]], "png", {width}, {height})
"""


def _lua(value) -> str:
    """Convert Python value to Lua string literal."""
    if isinstance(value, str):
        return f'"{value}"'
    return str(value)


# ---------------------------------------------------------------------------
# CSV export utilities
# ---------------------------------------------------------------------------


def to_csv(parsed: ParsedOutput, output_dir: str | Path) -> list[Path]:
    """Export all parsed results to CSV files in output_dir.

    Returns list of written file paths.
    """
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    targets = (
        (["s_parameters.csv"] if parsed.s_parameters else [])
        + (["voltage_probes.csv"] if parsed.voltage_probes else [])
        + [f"far_field_{i}.csv" for i, ff in enumerate(parsed.far_fields) if ff.theta]
        + [f"near_field_{i}.csv" for i, nf in enumerate(parsed.near_fields) if nf.x]
    )
    collisions = [str(out / name) for name in targets if (out / name).exists()]
    if collisions:
        raise FileExistsError("Existing result files; select a new output directory: " + ", ".join(collisions))

    # S-parameters
    if parsed.s_parameters:
        sp_path = out / "s_parameters.csv"
        with open(sp_path, "x", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "Frequency[Hz]", "SourcePort", "LoadPort",
                "S_Re", "S_Im", "|S|[dB]", "Configuration",
            ])
            for sp in parsed.s_parameters:
                writer.writerow([
                    sp.frequency, sp.source_port, sp.load_port,
                    sp.s_parameter.real, sp.s_parameter.imag,
                    sp.magnitude_db, sp.configuration,
                ])
        written.append(sp_path)

    if parsed.voltage_probes:
        probe_path = out / "voltage_probes.csv"
        with probe_path.open("x", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["Frequency[Hz]", "Configuration", "Probe", "V_Re[V]", "V_Im[V]"])
            for probe in parsed.voltage_probes:
                writer.writerow([probe.frequency, probe.configuration, probe.name,
                                 probe.voltage.real, probe.voltage.imag])
        written.append(probe_path)

    # Far fields
    for i, ff in enumerate(parsed.far_fields):
        ff_path = out / f"far_field_{i}.csv"
        rows = ff.to_csv_rows()
        if rows:
            with open(ff_path, "x", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
            written.append(ff_path)

    # Near fields
    for i, nf in enumerate(parsed.near_fields):
        nf_path = out / f"near_field_{i}.csv"
        rows = nf.to_csv_rows()
        if rows:
            with open(nf_path, "x", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                writer.writeheader()
                writer.writerows(rows)
            written.append(nf_path)

    return written


# ---------------------------------------------------------------------------
# POSTFEKO session (.pfs) manipulation
# ---------------------------------------------------------------------------


def parse_pfs_graph_data(pfs_content: str) -> dict[str, Any]:
    """Parse a .pfg (POSTFEKO graph) file for numeric data export.

    .pfg files contain graph trace data in a structured text format.
    Returns dict with traces keyed by label, each containing x/y data arrays.
    """
    traces = {}
    current_trace = None
    current_x = []
    current_y = []

    for line in pfs_content.splitlines():
        label_match = re.match(r'^\s*Label\s*=\s*"(.+)"', line, re.IGNORECASE)
        if label_match:
            if current_trace is not None:
                traces[current_trace] = {"x": current_x, "y": current_y}
            current_trace = label_match.group(1)
            current_x = []
            current_y = []
            continue

        if current_trace is not None:
            parts = line.strip().split()
            if len(parts) >= 2:
                try:
                    current_x.append(float(parts[0]))
                    current_y.append(float(parts[1]))
                except ValueError:
                    pass

    if current_trace is not None:
        traces[current_trace] = {"x": current_x, "y": current_y}

    return {"traces": traces}
