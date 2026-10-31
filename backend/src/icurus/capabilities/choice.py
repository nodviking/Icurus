"""The choice among shortlisted chains (spec p. 66 §C.2). The `chain_id` enum is built per
request from the shortlist ids, so the language model cannot name a chain that was not offered."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, create_model


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ask_index: int
    chain_id: str
    reason: str


class ChoiceSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    choices: list[Choice]
    extra_context: list[Choice]
    decline: str | None


def choice_set_for(chain_ids: list[str]) -> type[ChoiceSet]:
    """A ChoiceSet whose chain_id accepts only the given ids."""
    if not chain_ids:
        raise ValueError("a choice needs at least one candidate chain")
    ids = Literal[tuple(chain_ids)]  # type: ignore[valid-type]
    choice = create_model("Choice", __config__=ConfigDict(extra="forbid"), ask_index=(int, ...), chain_id=(ids, ...), reason=(str, ...))
    return create_model("ChoiceSet", __base__=None, __config__=ConfigDict(extra="forbid"), choices=(list[choice], ...), extra_context=(list[choice], ...), decline=(str | None, ...))  # type: ignore[return-value]
