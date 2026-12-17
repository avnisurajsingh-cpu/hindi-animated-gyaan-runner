"""Runtime supervision, health auditing and bounded recovery for pipeline agents.

This module never edits source code at runtime. It retries idempotent agent tasks once,
uses an explicitly supplied safe fallback when available, and records unresolved faults.
"""
from __future__ import annotations

import inspect
from typing import Any, Callable


class AgentHealthRepairAgent:
    """Supervises agent handoffs and reports missing, failed and recovered stages."""

    name = "agent_health_repair"

    def __init__(self, retries: int = 1) -> None:
        self.retries = max(0, min(int(retries), 2))

    def run(
        self,
        agent: Any,
        context: Any,
        operation: Callable[[], Any],
        fallback: Callable[[], Any] | None = None,
    ) -> Any:
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                result = agent.run(context, operation)
                if attempt:
                    context.record(self.name, "recovered", target=agent.name,
                                   repair="bounded_retry", attempts=attempt + 1)
                return result
            except Exception as exc:
                last_error = exc
                context.record(self.name, "repair_attempt", target=agent.name,
                               attempt=attempt + 1, error=type(exc).__name__)
        if fallback is not None:
            try:
                result = fallback()
                context.record(agent.name, "recovered", repair="safe_fallback",
                               error=type(last_error).__name__ if last_error else "unknown")
                context.record(self.name, "recovered", target=agent.name,
                               repair="safe_fallback")
                return result
            except Exception as fallback_error:
                context.record(self.name, "repair_failed", target=agent.name,
                               error=type(fallback_error).__name__)
                raise
        context.record(self.name, "repair_failed", target=agent.name,
                       error=type(last_error).__name__ if last_error else "unknown",
                       reason="No safe fallback registered")
        raise last_error  # type: ignore[misc]

    async def arun(
        self,
        agent: Any,
        context: Any,
        operation: Callable[[], Any],
        fallback: Callable[[], Any] | None = None,
        *,
        retry_safe: bool = True,
    ) -> Any:
        """Supervise async work; never repeat non-idempotent operations by default."""
        last_error: Exception | None = None
        max_attempts = self.retries + 1 if retry_safe else 1
        for attempt in range(max_attempts):
            try:
                result = await agent.arun(context, operation)
                if attempt:
                    context.record(self.name, "recovered", target=agent.name,
                                   repair="bounded_retry", attempts=attempt + 1)
                return result
            except Exception as exc:
                last_error = exc
                context.record(self.name, "repair_attempt", target=agent.name,
                               attempt=attempt + 1, retry_safe=retry_safe,
                               error=type(exc).__name__)
        if fallback is not None:
            try:
                result = fallback()
                if inspect.isawaitable(result):
                    result = await result
                context.record(agent.name, "recovered", repair="safe_fallback")
                context.record(self.name, "recovered", target=agent.name,
                               repair="safe_fallback")
                return result
            except Exception as fallback_error:
                context.record(self.name, "repair_failed", target=agent.name,
                               error=type(fallback_error).__name__)
                raise
        context.record(self.name, "repair_failed", target=agent.name,
                       error=type(last_error).__name__ if last_error else "unknown",
                       reason=("Non-idempotent operation was not retried" if not retry_safe
                               else "No safe fallback registered"))
        raise last_error  # type: ignore[misc]

    def audit(self, context: Any, analytics_expected: bool = False) -> dict[str, Any]:
        expected = [
            "competitor_research", "topic_strategy", "hindi_scriptwriter",
            "seo_metadata", "scene_visuals", "voice_sound", "video_editor",
            "thumbnail", "quality_control", "telegram_approval",
        ]
        expected.append("analytics_optimization")
        stages = list(getattr(context, "stages", []))
        by_agent: dict[str, list[dict[str, Any]]] = {}
        for stage in stages:
            by_agent.setdefault(str(stage.get("agent", "unknown")), []).append(stage)

        report: dict[str, Any] = {}
        for name in expected:
            records = by_agent.get(name, [])
            if not records:
                if name == "analytics_optimization" and not analytics_expected:
                    report[name] = {"status": "skipped", "reason": "No public upload; analytics is post-publish only"}
                else:
                    report[name] = {"status": "missing", "reason": "No execution record"}
                continue
            statuses = [str(item.get("status", "")) for item in records]
            repair_events = [item for item in stages
                             if item.get("target") == name and
                             item.get("agent") == self.name]
            if any(item.get("status") == "repair_failed" for item in repair_events):
                state = "repair_failed"
            elif any(item.get("status") == "recovered" for item in repair_events) or "recovered" in statuses:
                state = "recovered"
            elif "failed" in statuses and "completed" not in statuses:
                state = "failed"
            elif any(value in ("completed", "approved", "rejected", "pending") for value in statuses):
                state = "completed"
            else:
                state = statuses[-1] or "unknown"
            report[name] = {"status": state, "executions": len(records)}

        # Execution records alone are insufficient: verify key downstream artifacts.
        required_outputs = {
            "competitor_research": "competitor_research",
            "topic_strategy": "topic",
            "hindi_scriptwriter": "script",
            "video_editor": "rendered",
            "quality_control": "qc",
            "thumbnail": "thumbnail",
            "telegram_approval": "telegram_decision",
        }
        for agent_name, data_key in required_outputs.items():
            value = getattr(context, "data", {}).get(data_key)
            if report.get(agent_name, {}).get("status") in ("completed", "recovered"):
                valid = value is not None and value != ""
                if isinstance(value, (dict, list, tuple, str)):
                    valid = valid and len(value) > 0
                if not valid:
                    report[agent_name] = {
                        "status": "invalid_output",
                        "reason": "Required job artifact '" + data_key + "' is missing or empty",
                    }

        missing_or_failed = [
            name for name, item in report.items()
            if item["status"] in ("missing", "failed", "repair_failed", "invalid_output")
        ]
        recovered = [name for name, item in report.items()
                     if item["status"] == "recovered"]
        result = {
            "status": "passed" if not missing_or_failed else "needs_attention",
            "expected_agents": len(expected),
            "reported_agents": len(report),
            "recovered_agents": recovered,
            "issues": missing_or_failed,
            "agents": report,
            "output_contracts_checked": len(required_outputs),
            "policy": "Retry is bounded; unsafe or missing outputs are never fabricated. Source-code repair requires a tested code change.",
        }
        context.data["agent_health"] = result
        context.record(self.name, result["status"], issues=missing_or_failed,
                       recovered=recovered)
        return result
