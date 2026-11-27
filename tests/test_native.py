import os
import subprocess
from pathlib import Path

import pytest

from feko_mcp.server import generate_can_harness_script, generate_model_script, generate_pre_file, parse_out_file


def run(bin_dir, directory, program, *args):
    executable = bin_dir / (program + (".exe" if os.name == "nt" else ""))
    process = subprocess.run(
        [str(executable), *args], cwd=directory, capture_output=True,
        text=True, errors="replace", timeout=45,
    )
    assert process.returncode == 0, process.stdout + process.stderr


@pytest.mark.skipif(os.environ.get("FEKO_MCP_NATIVE") != "1", reason="Requires licensed FEKO")
@pytest.mark.parametrize("backend", ["pre", "lua"])
def test_two_port(backend, tmp_path):
    bin_dir = Path(os.environ["FEKO_HOME"]) / "bin"
    geometry = [
        dict(type="line", label="feed_a", z1=-0.3, z2=0.3),
        dict(type="rectangle", label="plate", corner_x=2, width=0.4, depth=0.2),
        dict(type="line", label="feed_b", x1=0.8, x2=0.8, z1=-0.3, z2=0.3),
    ]
    ports = [
        dict(label="PortA", wire_label="feed_a", location="Middle"),
        dict(label="PortB", wire_label="feed_b", location="Middle"),
    ]
    args = dict(model_name="two_port", mesh_edge_length="0.08",
                geometry_elements=geometry, ports=ports, s_parameters=True)
    if backend == "pre":
        script = generate_pre_file(frequency="200e6", **args)
        (tmp_path / "two_port.pre").write_text(script, encoding="utf-8")
        run(bin_dir, tmp_path, "prefeko", "two_port")
        run(bin_dir, tmp_path, "runfeko", "two_port", "-np", "1", "--no-execute-prefeko")
        expected_frequencies = [200e6]
    else:
        script = generate_model_script(
            frequency_start="200e6", frequency_stop="210e6", frequency_step="10e6",
            parallel_enabled=False, far_field_theta_step="30", far_field_phi_step="30", **args,
        )
        (tmp_path / "two_port.lua").write_text(script, encoding="utf-8")
        run(bin_dir, tmp_path, "cadfeko", "--non-interactive", "--run-script", "two_port.lua")
        expected_frequencies = [200e6, 210e6]

    result = parse_out_file(str(tmp_path / "two_port.out"))
    assert result["completed"] and not result["has_errors"], result
    assert result["frequencies"] == expected_frequencies
    for frequency in expected_frequencies:
        groups = [row for row in result["s_parameters"] if row["freq"] == frequency
                  and (backend == "pre" or row["configuration"] == "SParameter1")]
        assert len(groups) == 4
        assert {(row["src"], row["load"]) for row in groups} == {(1, 1), (1, 2), (2, 1), (2, 2)}
    assert any(summary["has_complex_fields"] for summary in result["far_fields_summary"])
    assert result["total_runtime_s"] > 0 and result["peak_memory_mb"] > 0


@pytest.mark.skipif(os.environ.get("FEKO_MCP_NATIVE") != "1", reason="Requires licensed FEKO")
@pytest.mark.parametrize("excitation,receiver,source_card", [
    ("differential", "rc", "AK:"), ("plane_wave", "resistive", "A0:"),
])
def test_native_can_harness(excitation, receiver, source_card, tmp_path):
    bin_dir = Path(os.environ["FEKO_HOME"]) / "bin"
    script = generate_can_harness_script(
        model_name="can", excitation=excitation, receiver_model=receiver,
        frequency_stop_hz=10e6, frequency_points=3,
    )
    (tmp_path / "can.lua").write_text(script, encoding="utf-8")
    run(bin_dir, tmp_path, "cadfeko", "--non-interactive", "--run-script", "can.lua")
    pre = (tmp_path / "can.pre").read_text(encoding="utf-8")
    assert sum(line.startswith("CS:") for line in pre.splitlines()) == 3
    assert sum(line.startswith("CI:") and ".VoltageProbe." in line for line in pre.splitlines()) == 9
    assert any(line.startswith(source_card) for line in pre.splitlines())
    (tmp_path / "reopen.lua").write_text(
        """local app = cf.Application.GetInstance()
local project = app:Load({"can.cfx"})
local h = project.Contents.CableHarnesses[1]
assert(project.Definitions.Cables.Paths.Count == 3)
assert(h.CableInstances.Count == 3 and h.Connectors.Count == 4)
for _, cable in ipairs(h.CableInstances:Items()) do
    for _, signal in ipairs(cable.Signals:Items()) do
        assert(signal.Source.Label == signal.Label and signal.Destination.Label == signal.Label)
    end
end
local components = h.CableSchematic.Components
for _, node in ipairs({"A", "B"}) do
    assert(tonumber(components["Term_" .. node .. "_H"].Resistance) == 60)
    assert(tonumber(components["Term_" .. node .. "_L"].Resistance) == 60)
    assert(tonumber(components["Term_" .. node .. "_C"].Capacitance) == 4.7e-9)
end
""", encoding="utf-8",
    )
    run(bin_dir, tmp_path, "cadfeko", "--non-interactive", "--run-script", "reopen.lua")
