"""Helpers for deriving thesis-mode capacity from process-step hours."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from software_process_sim.thesis_mode import DEFAULT_PHASE_HOURS, DEFAULT_PHASE_PATHS, MethodConfig


DEFAULT_TEAM_SIZE = 5
DEFAULT_HOURS_PER_DEVELOPER_DAY = 8.0
DEFAULT_LABOR_HOURS_PER_DAY = DEFAULT_TEAM_SIZE * DEFAULT_HOURS_PER_DEVELOPER_DAY


def phase_path_for(method: str, method_payload: dict[str, Any]) -> list[str]:
    return [str(phase).upper() for phase in method_payload.get("phase_path", DEFAULT_PHASE_PATHS[method])]


def phase_hours_for(method_payload: dict[str, Any]) -> dict[str, float]:
    hours = dict(DEFAULT_PHASE_HOURS)
    hours.update({str(key).upper(): float(value) for key, value in method_payload.get("phase_hours", {}).items()})
    return hours


def total_hours_for_payload_method(method: str, method_payload: dict[str, Any]) -> float:
    phase_path = phase_path_for(method, method_payload)
    phase_hours = phase_hours_for(method_payload)
    return sum(phase_hours[phase] for phase in phase_path)


def apply_fixed_labor_capacity_to_payload(payload: dict[str, Any], labor_hours_per_day: float) -> dict[str, Any]:
    updated = deepcopy(payload)
    for method, method_payload in updated["methods"].items():
        method_name = str(method).upper()
        total_hours = total_hours_for_payload_method(method_name, method_payload)
        if total_hours <= 0:
            raise ValueError(f"{method_name} has non-positive total process hours.")
        method_payload["base_delivery_capacity_per_day"] = labor_hours_per_day / total_hours
    updated.setdefault("metadata", {})["capacity_model"] = "fixed_labor_hours"
    updated["metadata"]["labor_hours_per_day"] = labor_hours_per_day
    updated["metadata"]["activity_cost_only"] = True
    return updated


def total_hours_for_method_config(method: str, config: MethodConfig) -> float:
    phase_path = list(config.phase_path or DEFAULT_PHASE_PATHS[method])
    phase_hours = dict(DEFAULT_PHASE_HOURS)
    phase_hours.update(config.phase_hours)
    return sum(phase_hours[phase] for phase in phase_path)


def derived_capacity_for_method_config(method: str, config: MethodConfig, labor_hours_per_day: float) -> float:
    total_hours = total_hours_for_method_config(method, config)
    if total_hours <= 0:
        raise ValueError(f"{method} has non-positive total process hours.")
    return labor_hours_per_day / total_hours
