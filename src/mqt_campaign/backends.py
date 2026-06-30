"""Qiskit fake backend loading and backend metadata extraction."""

from __future__ import annotations

import importlib
import inspect
import re
from typing import Any


def normalize_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def snake_case_class_name(name: str) -> str:
    s1 = re.sub("(.)([A-Z][a-z]+)", r"\1_\2", name)
    s2 = re.sub("([a-z0-9])([A-Z])", r"\1_\2", s1)
    return s2.lower()


def safe_call_no_args(obj: Any) -> Any:
    return obj() if callable(obj) else obj


def backend_name_candidates(backend: Any) -> set[str]:
    candidates: set[str] = {backend.__class__.__name__, snake_case_class_name(backend.__class__.__name__)}

    for attr_name in ("name", "backend_name"):
        attr = getattr(backend, attr_name, None)
        if attr is not None:
            try:
                candidates.add(str(safe_call_no_args(attr)))
            except Exception:
                pass

    try:
        config = backend.configuration()
        for attr_name in ("backend_name", "name"):
            attr = getattr(config, attr_name, None)
            if attr is not None:
                candidates.add(str(safe_call_no_args(attr)))
    except Exception:
        pass

    simplified: set[str] = set()
    for item in candidates:
        simplified.add(item.replace("Fake", "", 1).replace("V2", ""))
        simplified.add(item.replace("_v2", ""))
    candidates.update(simplified)
    return candidates


def backend_matches(backend: Any, requested_name: str) -> bool:
    requested = normalize_name(requested_name)
    return any(normalize_name(candidate) == requested for candidate in backend_name_candidates(backend))


def instantiate_fake_backend_class(cls: type, min_qubits: int) -> Any:
    if cls.__name__ == "GenericBackendV2":
        return cls(num_qubits=min_qubits)

    signature = inspect.signature(cls)
    required = [
        p
        for p in signature.parameters.values()
        if p.default is inspect.Parameter.empty
        and p.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD, inspect.Parameter.KEYWORD_ONLY)
    ]
    if not required:
        return cls()
    if len(required) == 1 and required[0].name in {"num_qubits", "n_qubits"}:
        return cls(min_qubits)
    raise RuntimeError(f"Unsupported constructor for {cls.__name__}: {signature}")


def load_fake_backend(requested_name: str, min_qubits: int) -> Any:
    errors: list[str] = []
    module_names = ["qiskit_ibm_runtime.fake_provider", "qiskit.providers.fake_provider"]

    try:
        runtime_fake_provider = importlib.import_module("qiskit_ibm_runtime.fake_provider")
        provider_cls = getattr(runtime_fake_provider, "FakeProviderForBackendV2", None)
        if provider_cls is not None:
            provider = provider_cls()
            try:
                backend = provider.backend(requested_name)
                if backend is not None:
                    return backend
            except Exception as exc:
                errors.append(f"provider.backend failed: {exc}")
            try:
                for backend in provider.backends():
                    if backend_matches(backend, requested_name):
                        return backend
            except Exception as exc:
                errors.append(f"provider.backends failed: {exc}")
    except Exception as exc:
        errors.append(f"qiskit_ibm_runtime.fake_provider unavailable: {exc}")

    for module_name in module_names:
        try:
            module = importlib.import_module(module_name)
        except Exception as exc:
            errors.append(f"{module_name} unavailable: {exc}")
            continue

        for attr_name in dir(module):
            if not attr_name.startswith("Fake") and attr_name != "GenericBackendV2":
                continue
            if "Provider" in attr_name:
                continue
            attr = getattr(module, attr_name)
            if not inspect.isclass(attr):
                continue
            candidate_names = {
                attr_name,
                snake_case_class_name(attr_name),
                attr_name.replace("Fake", "", 1).replace("V2", ""),
                snake_case_class_name(attr_name).replace("_v2", ""),
            }
            if any(normalize_name(n) == normalize_name(requested_name) for n in candidate_names):
                try:
                    return instantiate_fake_backend_class(attr, min_qubits=min_qubits)
                except Exception as exc:
                    errors.append(f"could not instantiate {module_name}.{attr_name}: {exc}")

    raise RuntimeError(
        f"Fake backend {requested_name!r} was not found. Notes: {'; '.join(errors)}"
    )


def get_backend_display_name(backend: Any) -> str:
    for attr_name in ("name", "backend_name"):
        attr = getattr(backend, attr_name, None)
        if attr is not None:
            try:
                return str(safe_call_no_args(attr))
            except Exception:
                pass
    try:
        return str(backend.configuration().backend_name)
    except Exception:
        return backend.__class__.__name__


def get_backend_num_qubits(backend: Any) -> int | None:
    for attr_name in ("num_qubits", "n_qubits"):
        attr = getattr(backend, attr_name, None)
        if attr is not None:
            try:
                return int(safe_call_no_args(attr))
            except Exception:
                pass
    try:
        return int(backend.configuration().n_qubits)
    except Exception:
        pass
    try:
        target = getattr(backend, "target", None)
        if target is not None and getattr(target, "num_qubits", None) is not None:
            return int(target.num_qubits)
    except Exception:
        pass
    return None


def get_backend_basis_gates(backend: Any) -> list[str]:
    values: list[str] = []
    try:
        operation_names = getattr(backend, "operation_names", None)
        if operation_names is not None:
            values.extend(str(x) for x in operation_names)
    except Exception:
        pass
    try:
        target = getattr(backend, "target", None)
        if target is not None and getattr(target, "operation_names", None) is not None:
            values.extend(str(x) for x in target.operation_names)
    except Exception:
        pass
    try:
        basis_gates = getattr(backend.configuration(), "basis_gates", None)
        if basis_gates is not None:
            values.extend(str(x) for x in basis_gates)
    except Exception:
        pass
    return sorted(set(values))


def coupling_map_to_edges(coupling_map: Any) -> list[list[int]]:
    if coupling_map is None:
        return []
    try:
        if hasattr(coupling_map, "get_edges"):
            return [[int(a), int(b)] for a, b in coupling_map.get_edges()]
    except Exception:
        pass
    try:
        return [[int(a), int(b)] for a, b in coupling_map]
    except Exception:
        return []


def get_backend_coupling_map(backend: Any) -> list[list[int]] | None:
    try:
        edges = coupling_map_to_edges(getattr(backend, "coupling_map", None))
        if edges:
            return edges
    except Exception:
        pass
    try:
        target = getattr(backend, "target", None)
        if target is not None and hasattr(target, "build_coupling_map"):
            edges = coupling_map_to_edges(target.build_coupling_map())
            if edges:
                return edges
    except Exception:
        pass
    try:
        edges = coupling_map_to_edges(getattr(backend.configuration(), "coupling_map", None))
        if edges:
            return edges
    except Exception:
        pass
    return None


def backend_metadata(backend: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "class": f"{backend.__class__.__module__}.{backend.__class__.__name__}",
        "backend_name_candidates": sorted(backend_name_candidates(backend)),
    }
    for attr_name in ("version", "backend_version", "description", "online_date", "simulator"):
        attr = getattr(backend, attr_name, None)
        if attr is not None:
            try:
                data[attr_name] = safe_call_no_args(attr)
            except Exception:
                pass
    return data
