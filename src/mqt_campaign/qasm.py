"""Circuit export helpers with OpenQASM preferred and QPY as lossless fallback."""

from __future__ import annotations

from pathlib import Path
from typing import Any


class QasmExportError(RuntimeError):
    pass


def export_openqasm(circuit: Any, path: Path) -> dict[str, str | None]:
    """Persist a circuit, preferring OpenQASM 3/2 and falling back to QPY.

    OpenQASM cannot represent every valid Qiskit circuit. QPY is Qiskit's
    lossless circuit serialization format, so serialization limitations must
    not turn an otherwise runnable benchmark into a failed campaign run.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    qasm3_error: Exception | None = None
    qasm2_error: Exception | None = None
    legacy_error: Exception | None = None

    try:
        from qiskit import qasm3

        text = qasm3.dumps(circuit)
        path.write_text(text, encoding="utf-8")
        return {"path": str(path), "version": "3", "fallback_reason": None}
    except Exception as exc:
        qasm3_error = exc

    try:
        from qiskit import qasm2

        text = qasm2.dumps(circuit)
        path.write_text(text, encoding="utf-8")
        return {
            "path": str(path),
            "version": "2",
            "fallback_reason": f"OpenQASM 3 export failed: {qasm3_error}",
        }
    except Exception as exc:
        qasm2_error = exc

    legacy_qasm = getattr(circuit, "qasm", None)
    if callable(legacy_qasm):
        try:
            path.write_text(legacy_qasm(), encoding="utf-8")
            return {
                "path": str(path),
                "version": "2-legacy",
                "fallback_reason": (
                    f"OpenQASM 3 export failed: {qasm3_error}; "
                    f"OpenQASM 2 export failed: {qasm2_error}"
                ),
            }
        except Exception as exc:
            legacy_error = exc

    qpy_path = path.with_suffix(".qpy")
    temp_qpy = qpy_path.with_name(f".{qpy_path.name}.tmp")
    try:
        from qiskit import qpy

        with temp_qpy.open("wb") as handle:
            qpy.dump(circuit, handle)
        temp_qpy.replace(qpy_path)
        path.unlink(missing_ok=True)
        return {
            "path": str(qpy_path),
            "version": "qpy",
            "fallback_reason": (
                f"OpenQASM 3 export failed: {qasm3_error}; "
                f"OpenQASM 2 export failed: {qasm2_error}; "
                f"legacy export failed: {legacy_error or 'QuantumCircuit.qasm unavailable'}"
            ),
        }
    except Exception as qpy_error:
        temp_qpy.unlink(missing_ok=True)
        raise QasmExportError(
            "Could not serialize circuit. "
            f"qasm3_error={qasm3_error}; "
            f"qasm2_error={qasm2_error}; "
            f"legacy_error={legacy_error or 'QuantumCircuit.qasm unavailable'}; "
            f"qpy_error={qpy_error}"
        ) from qpy_error
