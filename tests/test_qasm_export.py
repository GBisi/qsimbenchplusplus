from pathlib import Path

from qiskit import QuantumCircuit, qasm2, qasm3, qpy

from mqt_campaign.qasm import export_openqasm


def _raise(message: str):
    def inner(*args, **kwargs):
        raise ValueError(message)

    return inner


def test_export_falls_back_to_qpy_when_openqasm_is_unrepresentable(monkeypatch, tmp_path):
    circuit = QuantumCircuit(2, 2)
    circuit.h(0)
    circuit.cx(0, 1)
    circuit.measure([0, 1], [0, 1])

    monkeypatch.setattr(qasm3, "dumps", _raise("forced qasm3 failure"))
    monkeypatch.setattr(qasm2, "dumps", _raise("forced qasm2 failure"))

    requested_path = tmp_path / "circuit.qasm"
    result = export_openqasm(circuit, requested_path)

    assert result["version"] == "qpy"
    assert "forced qasm3 failure" in str(result["fallback_reason"])
    assert "forced qasm2 failure" in str(result["fallback_reason"])

    actual_path = Path(str(result["path"]))
    assert actual_path.suffix == ".qpy"
    assert actual_path.is_file()
    assert not requested_path.exists()

    with actual_path.open("rb") as handle:
        restored = qpy.load(handle)

    assert len(restored) == 1
    assert restored[0].num_qubits == circuit.num_qubits
    assert restored[0].num_clbits == circuit.num_clbits
    assert restored[0].count_ops() == circuit.count_ops()
