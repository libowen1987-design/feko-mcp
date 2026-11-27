-- Illustrative frequency-domain CAN network, with all geometry lengths in mm.
-- A ── trunk/2 ── J ── trunk/2 ── B, plus J ── stub ── C.
local filename = spec.model_name .. ".cfx"
for _, extension in ipairs({".cfx", ".pre", ".cfm", ".fek", ".out", ".bof"}) do
    local existing = io.open(spec.model_name .. extension, "rb")
    if existing then
        existing:close()
        error("Use a fresh directory or model name: " .. spec.model_name .. extension)
    end
end

local app = cf.Application.GetInstance()
local project = app:NewProject()
local contents = project.Contents
project.ModelAttributes.Unit = cf.Enums.ModelUnitEnum.Millimetres
contents.SolutionSettings.GroundPlane.DefinitionMethod = cf.Enums.GroundPlaneDefinitionMethodEnum.PEC

local definitions = project.Definitions
local cable_defs = definitions.Cables
local insulation = definitions.Media.Dielectric:AddDielectric(2.3, 0, 1000)
insulation.Label = "Illustrative_Insulation"
local pair = cable_defs.CrossSections:AddTwistedPairWithInsulation(
    definitions.Media.PerfectElectricConductor, spec.core_radius_mm,
    insulation, spec.insulation_thickness_mm, cf.Enums.TwistDirectionEnum.Right,
    spec.twist_radius_mm, spec.twist_pitch_mm)
pair.Label = "Illustrative_TwistedPair"

local function path(label, x1, y1, x2, y2)
    local result = cable_defs.Paths:Add({
        cf.Point(x1, y1, spec.height_mm), cf.Point(x2, y2, spec.height_mm)})
    result.Label = label
    return result
end

local middle = spec.trunk_length_mm / 2
local aj = path("Trunk_A_J", 0, 0, middle, 0)
local jb = path("Trunk_J_B", middle, 0, spec.trunk_length_mm, 0)
local jc = path("Stub_J_C", middle, 0, middle, spec.stub_length_mm)
local harness = contents.CableHarnesses:Add()
harness.Label = "CAN_Harness"
harness.SolutionMethod = cf.Enums.CableHarnessSolutionMethodEnum.MTL
if spec.excitation == "plane_wave" then
    harness.CableCoupling = cf.Enums.CableHarnessCouplingEnum.Irradiating
elseif spec.radiate then
    harness.CableCoupling = cf.Enums.CableHarnessCouplingEnum.Radiating
else
    harness.CableCoupling = cf.Enums.CableHarnessCouplingEnum.CircuitCrosstalk
end
local pins = {"CAN_H", "CAN_L"}

local function connector(label, terminal, x, y)
    local item = harness.Connectors:Add(terminal, pins)
    item.Label = label
    item:SetSchematicLocation({x, y})
    return item
end

local a = connector("A", aj.StartTerminal, -40, 0)
local j = connector("J", aj.EndTerminal, -40, 45)
local b = connector("B", jb.EndTerminal, -40, 90)
local c = connector("C", jc.EndTerminal, 35, 45)

local function connect_pair(label, start_connector, stop_connector)
    local cable = harness.CableInstances:Add(pair, start_connector, stop_connector)
    cable.Label = label
    for i, pin in ipairs(pins) do
        local signal = cable.Signals[i]
        signal.Label = pin
        signal.Source = start_connector.Pins[pin]
        signal.Destination = stop_connector.Pins[pin]
    end
end

connect_pair("Cable_A_J", a, j)
connect_pair("Cable_J_B", j, b)
connect_pair("Cable_J_C", j, c)

local schematic = harness.CableSchematic
local components = schematic.Components
local function wire(first, second) schematic.Nets:AddNet(first, second) end
local function high(node) return node.Pins["CAN_H"].Terminal end
local function low(node) return node.Pins["CAN_L"].Terminal end
local function place(component, label, x, y)
    component.Label = label
    component:SetSchematicLocation({x, y})
    return component
end
local function resistor(label, value, x, y)
    local component = place(components:AddResistor(), label, x, y)
    component.Resistance = value
    return component
end
local function capacitor(label, value, x, y)
    local component = place(components:AddCapacitor(), label, x, y)
    component.Capacitance = value
    return component
end
local ga = place(components:AddGround(), "PECGround_A", 24, 7).Terminals[1]
local gb = place(components:AddGround(), "PECGround_B", 24, 97).Terminals[1]
local gc = place(components:AddGround(), "PECGround_C", 95, 56).Terminals[1]

local function split_termination(node, ground, x, y)
    local prefix = "Term_" .. node.Label
    local rh = resistor(prefix .. "_H", 60, x, y - 4)
    local rl = resistor(prefix .. "_L", 60, x, y + 4)
    local cap = capacitor(prefix .. "_C", 4.7e-9, x + 10, y)
    wire(high(node), rh.Terminals[1])
    wire(rh.Terminals[2], rl.Terminals[1])
    wire(rl.Terminals[2], low(node))
    wire(rh.Terminals[2], cap.Terminals[1])
    wire(cap.Terminals[2], ground)
end

split_termination(a, ga, 0, 3)
split_termination(b, gb, 0, 93)

local function receiver(node, ground, x, y)
    local prefix = "ECU_" .. node.Label
    if spec.receiver_model == "resistive" then
        local load = resistor(prefix .. "_Rdiff", 30000, x, y)
        wire(high(node), load.Terminals[1])
        wire(load.Terminals[2], low(node))
        return
    end
    local bond = resistor(prefix .. "_Bond", 0.1, x + 38, y + 8)
    wire(bond.Terminals[2], ground)
    for index, terminal in ipairs({high(node), low(node)}) do
        local suffix = index == 1 and "_H" or "_L"
        local row = y + (index - 1) * 16
        local series = resistor(prefix .. "_Series" .. suffix, 10, x, row)
        local rin = resistor(prefix .. "_Rin" .. suffix, 30000, x + 12, row)
        local cin = capacitor(prefix .. "_Cin" .. suffix, 20e-12, x + 24, row)
        wire(terminal, series.Terminals[1])
        wire(series.Terminals[2], rin.Terminals[1])
        wire(series.Terminals[2], cin.Terminals[1])
        wire(rin.Terminals[2], bond.Terminals[1])
        wire(cin.Terminals[2], bond.Terminals[1])
    end
end

if spec.receiver_model == "rc" then receiver(a, ga, 38, -2) end
receiver(b, gb, 38, 88)
receiver(c, gc, 105, 45)

local function probes(node, ground, x, y)
    local prefix = "Probe_" .. node.Label
    place(components:AddVoltageProbe(high(node), low(node)), prefix .. "_DM", x, y)
    place(components:AddVoltageProbe(high(node), ground), prefix .. "_H", x + 10, y)
    place(components:AddVoltageProbe(low(node), ground), prefix .. "_L", x + 20, y)
end

probes(a, ga, 0, -30)
probes(b, gb, 0, 120)
probes(c, gc, 48, 28)

local configurations = contents.SolutionConfigurations
if spec.excitation == "differential" then
    local output_h = resistor("TX_Output_H", spec.source_resistance_per_leg_ohm, -15, -16)
    local output_l = resistor("TX_Output_L", spec.source_resistance_per_leg_ohm, -15, -10)
    wire(output_h.Terminals[2], high(a))
    wire(output_l.Terminals[2], low(a))
    local port = contents.Ports:AddCablePort(harness, output_h.Terminals[1], output_l.Terminals[1])
    port.Label = "TX_Differential"
    port:SetSchematicLocation({-29, -18})
    local source = configurations.GlobalSources:AddVoltageSource(port)
    source.Magnitude = spec.source_voltage_v
    source.Impedance = spec.source_reference_ohm
else
    local wave = configurations.GlobalSources:AddPlaneWave(spec.theta_deg, spec.phi_deg)
    wave.Magnitude = spec.incident_field_v_per_m
    wave.PolarisationAngle = spec.polarisation_deg
end

local frequency = configurations.GlobalFrequency
local properties = frequency:GetProperties()
properties.Start = spec.frequency_start_hz
if spec.frequency_points == 1 then
    properties.RangeType = cf.Enums.FrequencyRangeTypeEnum.Single
else
    properties.RangeType = cf.Enums.FrequencyRangeTypeEnum.LogarithmicSpacedDiscrete
    properties.End = spec.frequency_stop_hz
    properties.NumberOfDiscreteValues = spec.frequency_points
end
frequency:SetProperties(properties)

app:SaveAs(filename)
assert(app.Launcher:RunPREFEKO().Succeeded, "PREFEKO failed. Inspect the native log and generated PRE.")
if spec.solve then
    app.Launcher.Settings.FEKO.Parallel.Enabled = false
    assert(app.Launcher:RunFEKO().Succeeded, "FEKO solver failed. Inspect the generated OUT.")
end
