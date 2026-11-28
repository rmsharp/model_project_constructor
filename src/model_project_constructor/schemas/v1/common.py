"""Shared literal type aliases, strict base class, and the v1 schema version constant."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictBase(BaseModel):
    """Base for every v1 schema.

    - ``extra="forbid"`` so typos in producer code fail loudly instead of
      silently dropping fields.
    - ``protected_namespaces=()`` disables Pydantic v2's warning on field names
      that start with ``model_`` (we have ``model_solution``, ``model_type``,
      ``model_registry_entry``; all are domain-meaningful, not Pydantic API
      collisions).
    """

    model_config = ConfigDict(extra="forbid", protected_namespaces=())


# The widest integer the graphs' checkpoint serializer carries: LangGraph's msgpack
# ``JsonPlusSerializer`` packs a signed or unsigned 64-bit integer and raises
# ``TypeError: Integer exceeds 64-bit range`` for anything else. Pydantic's ``int`` has no limit,
# so a report whose integer was past this range validated, created the host project, and then
# crashed the website graph at its first checkpoint (Session 312's finding). Both numbers are the
# serializer's own edges, and ``tests/schemas/test_checkpoint_int.py`` checks them against it.
CHECKPOINT_INT_MIN = -(2**63)
CHECKPOINT_INT_MAX = 2**64 - 1

# Every ``int`` field of a v1 schema uses this, never a bare ``int``: a graph dumps these schemas
# into its state. ``tests/schemas/test_checkpoint_int.py`` fails for one that does not; the one
# schema defined elsewhere (``DataSourceEntry``, in the data-agent package, which cannot import this
# module) holds its own copy of the bound, which ``tests/data_agent_package/test_checkpoint_int.py``
# pins to this one.
CheckpointInt = Annotated[int, Field(ge=CHECKPOINT_INT_MIN, le=CHECKPOINT_INT_MAX)]

CycleTime = Literal["strategic", "tactical", "operational", "continuous"]

RiskTier = Literal[
    "tier_1_critical",
    "tier_2_high",
    "tier_3_moderate",
    "tier_4_low",
]

ModelType = Literal[
    "supervised_classification",
    "supervised_regression",
    "unsupervised_clustering",
    "unsupervised_anomaly",
    "time_series",
    "reinforcement",
    "other",
]
