"""UK hospital department agents."""

from .catalog import *  # noqa: F403
from .catalog import ALL_DEPARTMENT_AGENT_CLASS_NAMES, DEPARTMENT_AGENT_CLASSES, build_department_agents

__all__ = ["ALL_DEPARTMENT_AGENT_CLASS_NAMES", "DEPARTMENT_AGENT_CLASSES", "build_department_agents", *ALL_DEPARTMENT_AGENT_CLASS_NAMES]
