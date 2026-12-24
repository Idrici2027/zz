"""Conservative tool bindings for the Android local agent."""

from __future__ import annotations


from .orchestration import ToolBinding
from .planning import Plan


_REVIEW_MARKERS = ("review", "inspect", "راجع", "راجعه", "راجعها", "افحصه", "افحصها")
_LIST_MARKERS = (
    "list",
    "files",
    "show workspace",
    "اعرض الملفات",
    "قائمة الملفات",
)
_WRITE_MARKERS = (
    "write",
    "create",
    "modify",
    "edit",
    "اكتب",
    "أنشئ",
    "انشئ",
    "عدل",
    "عدّل",
)
_READ_MARKERS = ("read", "open", "اقرأ", "اقرا", "افتح")
_WEB_MARKERS = (
    "read",
    "open",
    "browse",
    "visit",
    "fetch",
    "search",
    "اقرأ",
    "اقرا",
    "افتح",
    "تصفح",
    "زر",
    "اعرض",
    "ابحث",
)


def bind_local_plan(plan: Plan, first_call: ToolBinding) -> dict[str, ToolBinding]:
    """Bind all planned steps to registered local tools without inventing code.

    The model-selected first call handles the requested action. A subsequent
    explicit review clause reads the same artifact when possible. Final
    verification and explicit listing clauses use the workspace listing tool.
    Unsupported action clauses invalidate the whole binding instead of being
    mislabeled as a different operation.
    """

    if not plan.steps:
        return {}
    first_action = plan.steps[0].action.casefold()
    if first_call.tool_name == "write_artifact":
        supported_first_action = any(marker in first_action for marker in _WRITE_MARKERS)
    elif first_call.tool_name == "read_artifact":
        supported_first_action = any(marker in first_action for marker in _READ_MARKERS)
    elif first_call.tool_name == "list_workspace":
        supported_first_action = any(marker in first_action for marker in _LIST_MARKERS)
    elif first_call.tool_name == "read_url":
        supported_first_action = any(marker in first_action for marker in _WEB_MARKERS)
    else:
        supported_first_action = False
    if not supported_first_action:
        return {}

    bindings: dict[str, ToolBinding] = {plan.steps[0].step_id: first_call}
    first_is_write = first_call.tool_name == "write_artifact"
    artifact_path = first_call.arguments.get("path")
    first_url = first_call.arguments.get("url")
    for step in plan.steps[1:]:
        action = step.action.casefold()
        is_final_verification = action.startswith("verify success conditions:")
        if (
            first_call.tool_name == "read_url"
            and first_url
            and (
                is_final_verification
                or any(marker in action for marker in (*_REVIEW_MARKERS, *_WEB_MARKERS))
            )
        ):
            bindings[step.step_id] = ToolBinding("read_url", {"url": first_url})
        elif (
            not is_final_verification
            and first_is_write
            and artifact_path
            and any(marker in action for marker in _REVIEW_MARKERS)
        ):
            bindings[step.step_id] = ToolBinding("read_artifact", {"path": artifact_path})
        elif not is_final_verification and any(marker in action for marker in _LIST_MARKERS):
            bindings[step.step_id] = ToolBinding("list_workspace", {})
        elif is_final_verification:
            bindings[step.step_id] = ToolBinding("list_workspace", {})
        else:
            return {}
    return bindings


__all__ = ["bind_local_plan"]
