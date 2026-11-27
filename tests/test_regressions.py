import pytest

from feko_mcp.server import (
    export_results_csv, generate_can_harness_script, generate_model_script, generate_pre_file, parse_out_file,
)


def test_output_preserves_configuration_and_s_matrix_order(tmp_path):
    result_file = tmp_path / "example.out"
    result_file.write_text(
        """Altair Feko - Solver Version 2022.2-23547
Frequency: 2.00000E+08 Hz
CONFIGURATION: StandardConfiguration1
 S 1 1 0.7 0.0
CONFIGURATION: SParameter1
 S 2 1 0.3 0.1
 S 1 2 0.2 -0.1
Total times: 0.144 0.145
Peak memory usage during the whole solution: 1024 kByte
Finished: complete
""", encoding="utf-8",
    )
    result = parse_out_file(str(result_file))
    assert result["completed"] and not result["has_errors"]
    assert result["total_runtime_s"] == pytest.approx(0.145)
    assert result["peak_memory_mb"] == pytest.approx(1)
    rows = result["s_parameters"]
    assert [(row["src"], row["load"], row["re"]) for row in rows] == [(1,1,0.7),(1,2,0.3),(2,1,0.2)]
    assert [row["configuration"] for row in rows] == ["StandardConfiguration1", "SParameter1", "SParameter1"]
    assert export_results_csv(str(result_file), str(tmp_path))
    with pytest.raises(FileExistsError):
        export_results_csv(str(result_file), str(tmp_path))


@pytest.mark.parametrize("builder", [generate_pre_file, generate_model_script])
def test_invalid_wire_reference_is_rejected(builder):
    with pytest.raises(ValueError, match="wire_label"):
        builder(geometry_elements=[dict(type="line", label="dipole")],
                ports=[dict(wire_label="unknown")])


def test_non_integral_frequency_sweep_is_rejected():
    with pytest.raises(ValueError, match="whole frequency steps"):
        generate_model_script(frequency_start="200e6", frequency_stop="201e6", frequency_step="2e6")


@pytest.mark.parametrize("inputs, message", [
    ({"twist_radius_mm": 1}, "twist_radius_mm must exceed"),
    ({"frequency_points": 1}, "Use one point"),
    ({"model_name": "../other"}, "model_name must start"),
    ({"excitation": "plane_wave", "radiate": True}, "requires the differential"),
])
def test_can_input_checks(inputs, message):
    with pytest.raises(ValueError, match=message):
        generate_can_harness_script(**inputs)


def test_cable_probes_read_complex_voltage_and_export(tmp_path):
    out = tmp_path / "cable.out"
    out.write_text(
        """Frequency in Hz: FREQ = 1.00000E+07
CONFIGURATION: StandardConfiguration1
RESULTS FOR SPICE PROBES
 Probe_A_DM    |                 7.5781E-01  1.0062E-02   | Voltage probe
 Probe_A_H     |                 3.7891E-01  5.0316E-03   | Voltage probe
 Probe_I       |  1.00  0.05                             | Current probe
""", encoding="utf-8",
    )
    result = parse_out_file(str(out))
    assert result["voltage_probes_total"] == 2
    assert result["voltage_probes"][0] == {
        "freq": 1e7, "name": "Probe_A_DM", "configuration": "StandardConfiguration1",
        "re_v": 0.75781, "im_v": 0.010062,
    }
    assert export_results_csv(str(out), str(tmp_path)) == [str(tmp_path / "voltage_probes.csv")]
