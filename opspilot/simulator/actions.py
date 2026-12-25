"""The closed set of remediation actions the simulator understands."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from opspilot.simulator.models import ServiceName

ActionType = Literal[
    "rollback_deployment",
    "revert_config",
    "restart_service",
    "scale_service",
    "rotate_credential",
    "add_index",
    "increase_db_pool",
    "enable_circuit_breaker",
]
DEPLOYMENT_ACTIONS: frozenset[str] = frozenset({"rollback_deployment", "revert_config"})


class FixAction(BaseModel):
    """A machine-executable fix. Free text is never executed."""

    model_config = ConfigDict(extra="forbid")

    action: ActionType = Field(description="The remediation to run.")
    service: ServiceName = Field(description="The service the action is applied to.")
    deployment_id: str | None = Field(
        default=None,
        description="Required for rollback_deployment and revert_config, for example DEP-1234.",
    )

    @model_validator(mode="after")
    def _deployment_required(self) -> Self:
        if self.action in DEPLOYMENT_ACTIONS and not self.deployment_id:
            raise ValueError(f"{self.action} requires deployment_id")
        if self.action not in DEPLOYMENT_ACTIONS:
            self.deployment_id = None
        return self

    def describe(self) -> str:
        target = f" ({self.deployment_id})" if self.deployment_id else ""
        return f"{self.action.replace('_', ' ')} on {self.service}{target}"
