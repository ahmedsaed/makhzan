"""AI matching pipelines, declared as data: a registry and one transition function.

A **pipeline** is a named, ordered list of **stages**, for one department. A stage is a
model key (`policy.MODELS`), a prompt variant (`prompts.VARIANTS`) and a threshold key
(into each `policy.POLICIES` entry). What happens after a stage is scored, in
both reading orders, is the same rule everywhere (`transition`):

- a stage whose score (the lower of its two orders) is below its threshold
  ends the pair: decided `not_same` by that stage;
- one that passes hands the pair to the next stage;
- passing the last stage decides `same`.

A pipeline that does not decide (`decides=False`, the audit) only records its
scores: each stage still runs in order, and nothing is concluded.

Each department AI matching can serve has two (`DEFINED`):

- `match`: candidate pairs. H2O-Lightning (K2, description capped at 150 words;
  D25, 2026-11-27, replacing Kev), then pplx (K1, full description).
- `audit`: pairs the rules merged, scored by the first judge only and recorded
  (P12: no threshold is chosen yet; status counts each judge's scores below its
  threshold and below its floor).

Electronics' are named `match` and `audit`, as they always were; another department's
carry its slug (`match:computer-hardware`), and their stages name that department's prompt
variants (`prompts`) and its own threshold keys (`h2o:computer-hardware`, set by policy p3,
owner 2026-12-15). Same models: a department's prompt and pass marks are what differ.
Only the pipelines of departments in `policy.DOMAINS` are registered (`PIPELINES`): one
outside it has no jobs, no judges and no decisions until it is enabled, so defining it
changes nothing in production. A pair is offered only to its own department's pipeline
(`match_for`, `audit_for`), and a decision acts only while both listings are in the
department its pipeline is for (`decisions.load_ai_same`).

A stage that leaves the registry (Kev's, at D25) is not an error: a queued job
naming it is re-offered to its pipeline at the next sweep, which queues the
stage the pair now owes, and a standing decision whose stored scores name it is
re-scored like any other changed judge (`candidates.RescoreTrigger`).

A re-score is not a pipeline: a changed content hash or a new model or prompt
version re-queues the pair into the pipeline it was in. The group check (P14)
reads stored scores and triggers nothing.

Everything that acts on a pair asks this module: who enqueues (`triggers`), the
broker when a result arrives (`transition`, never `if stage == ...`), a worker
lease (`stages_for_models`), and a policy change recomputing decisions from
stored scores (`decide`). A new model, prompt or pipeline is a change here and
in `policy`/`prompt`, with no migration: tables store pipeline and stage names
as strings, validated against this registry.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from makhzan_schemas.ai.policy import ACTIVE, DOMAINS, JUDGE_FLOORS, MODELS, POLICIES, thresholds
from makhzan_schemas.ai.prompts import PROMPT_VERSIONS, VARIANTS

SAME, NOT_SAME = "same", "not_same"


@dataclass(frozen=True)
class Stage:
    """One step: which model reads the pair, in which prompt, judged by which threshold."""

    name: str
    model: str
    prompt: str
    #: Key into a policy's thresholds; None for a stage that only records.
    threshold: str | None

    @property
    def prompt_version(self) -> str:
        return PROMPT_VERSIONS[self.prompt]

    @property
    def model_version(self) -> str:
        return MODELS[self.model].model_version


@dataclass(frozen=True)
class Pipeline:
    name: str
    stages: tuple[Stage, ...]
    #: False: scores are recorded, no decision is written (the audit).
    decides: bool = True
    #: The department whose pairs it judges.
    domain: str = "electronics"

    def stage(self, name: str) -> Stage:
        for stage in self.stages:
            if stage.name == name:
                return stage
        raise ValueError(f"pipeline {self.name!r} has no stage {name!r}")


_H2O = Stage("h2o", model="h2o", prompt="K2-150", threshold="h2o")

ELECTRONICS = "electronics"
MATCH, AUDIT = "match", "audit"


def _department(domain: str) -> tuple[Pipeline, Pipeline]:
    """A department's match and audit pipelines, reading its own prompt variants and judged by
    its own threshold keys (`<judge>:<department>`, from policy p3)."""
    k2, k1 = f"{domain}/K2-150", f"{domain}/K1-full"
    return (
        Pipeline(
            f"{MATCH}:{domain}",
            (
                Stage("h2o", model="h2o", prompt=k2, threshold=f"h2o:{domain}"),
                Stage("pplx", model="pplx", prompt=k1, threshold=f"pplx:{domain}"),
            ),
            domain=domain,
        ),
        Pipeline(
            f"{AUDIT}:{domain}",
            (Stage("h2o", model="h2o", prompt=k2, threshold=None),),
            decides=False,
            domain=domain,
        ),
    )


#: Every department's pipelines, served or not.
DEFINED: dict[str, Pipeline] = {
    MATCH: Pipeline(
        MATCH,
        (_H2O, Stage("pplx", model="pplx", prompt="K1-full", threshold="pplx")),
    ),
    AUDIT: Pipeline(
        AUDIT, (Stage("h2o", model="h2o", prompt="K2-150", threshold=None),), decides=False
    ),
    **{p.name: p for p in _department("computer-hardware")},
}

#: The registered pipelines: those of the departments AI matching serves (`policy.DOMAINS`).
PIPELINES: dict[str, Pipeline] = {n: p for n, p in DEFINED.items() if p.domain in DOMAINS}


def _of_kind(kind: str, domain: str) -> str:
    name = kind if domain == ELECTRONICS else f"{kind}:{domain}"
    if name not in DEFINED:
        raise ValueError(f"no {kind} pipeline for department {domain!r}")
    return name


def match_for(domain: str) -> str:
    """The match pipeline a department's candidate pairs go to (`match` for electronics)."""
    return _of_kind(MATCH, domain)


def audit_for(domain: str) -> str:
    """The audit pipeline for a department's rules-merged pairs (`audit` for electronics)."""
    return _of_kind(AUDIT, domain)


def pipeline(name: str) -> Pipeline:
    """A registered pipeline; an unknown name is an error (a stored row naming
    one is refused, never guessed at)."""
    try:
        return PIPELINES[name]
    except KeyError:
        raise ValueError(f"no AI pipeline {name!r} (known: {sorted(PIPELINES)})") from None


def check_registry() -> None:
    """Every stage names a known model and prompt, every deciding stage a
    threshold the active policy defines, and stage names are unique per
    pipeline; every defined pipeline, served or not. Run at import, so a broken
    registry never starts. An older policy may lack a current stage's threshold
    (`p1` has no `h2o`): it is the record of what decisions were made under,
    and recomputing with it raises."""
    for p in {**DEFINED, **PIPELINES}.values():
        if not p.stages:
            raise ValueError(f"pipeline {p.name!r} has no stages")
        names = [s.name for s in p.stages]
        if len(set(names)) != len(names):
            raise ValueError(f"pipeline {p.name!r} repeats a stage name")
        for s in p.stages:
            if s.model not in MODELS:
                raise ValueError(f"{p.name}.{s.name}: unknown model {s.model!r}")
            if s.prompt not in VARIANTS:
                raise ValueError(f"{p.name}.{s.name}: unknown prompt {s.prompt!r}")
            if p.decides and s.threshold is None:
                raise ValueError(f"{p.name}.{s.name}: a deciding stage needs a threshold")
            if s.threshold is not None and s.threshold not in POLICIES[ACTIVE]:
                raise ValueError(f"policy {ACTIVE!r} has no threshold {s.threshold!r}")


check_registry()


def stages_for_models(models: set[str] | frozenset[str]) -> list[tuple[str, str]]:
    """The (pipeline, stage) pairs a worker serving these model keys may lease."""
    return [(p.name, s.name) for p in PIPELINES.values() for s in p.stages if s.model in models]


# --- the one transition rule ----------------------------------------------------------------

#: What to do next: score a stage, write a decision, or (a non-deciding
#: pipeline whose stages are all scored) only record.
SCORE, DECIDE, RECORD = "score", "decide", "record"

#: One stage's two reading orders: {"ab": p, "ba": p}, either possibly missing.
Scores = Mapping[str, Mapping[str, float | None]]


@dataclass(frozen=True)
class Step:
    action: str
    #: For SCORE: the stage still owed its two orders.
    stage: str | None = None
    #: For DECIDE: `same` or `not_same`, and the stage that settled it.
    outcome: str | None = None
    decided_by: str | None = None
    #: Each scored stage's lower score, in stage order.
    mins: tuple[tuple[str, float], ...] = ()


def _lower(orders: Mapping[str, float | None] | None) -> float | None:
    if not orders or orders.get("ab") is None or orders.get("ba") is None:
        return None
    return min(orders["ab"], orders["ba"])


def refuses_alone(name: str, stage: Stage, policy: str = ACTIVE) -> float | None:
    """The score below which **one** reading order settles `stage` of deciding pipeline
    `name` as "no", so its other order is never scored; None in a recording pipeline (the
    audit's statistics read both orders) or for a stage with no threshold.

    It is the stage's pass mark, or the stage's model's confident-no floor (P14,
    `policy.JUDGE_FLOORS`) where that is lower: the floor reads a decision's lower score,
    and an order below the floor is below it whatever the other order says. So one order
    decides exactly what both would have: the outcome, the deciding stage, and whether the
    decision is a confident "no"."""
    p = pipeline(name)
    if not p.decides or stage.threshold is None:
        return None
    limits = thresholds(policy)
    if stage.threshold not in limits:
        return None
    mark = limits[stage.threshold]
    floor = JUDGE_FLOORS.get(stage.model)
    return mark if floor is None else min(mark, floor)


def _settled_alone(
    name: str, stage: Stage, orders: Mapping[str, float | None] | None, policy: str
) -> float | None:
    """The one scored order's score when it refuses the stage alone (`refuses_alone`)."""
    mark = refuses_alone(name, stage, policy)
    if mark is None or not orders:
        return None
    present = [v for v in (orders.get("ab"), orders.get("ba")) if v is not None]
    low = min(present, default=None)
    return low if low is not None and low < mark else None


def transition(name: str, scores: Scores, policy: str = ACTIVE) -> Step:
    """The next step for a pair in pipeline `name`, given its stored scores
    by stage name. Pure: the broker calls it after every result, and a policy
    change calls it over stored scores, with no model.

    Both reading orders are required (P11), with one exception: in a deciding
    pipeline, one order below `refuses_alone`'s mark settles the stage as "no"
    (the other could only lower the pair's score). One order never says "yes".
    """
    p = pipeline(name)
    limits = thresholds(policy)
    mins: list[tuple[str, float]] = []
    for stage in p.stages:
        low = _lower(scores.get(stage.name))
        if low is None:
            alone = _settled_alone(name, stage, scores.get(stage.name), policy)
            if alone is not None:
                mins.append((stage.name, alone))
                return Step(DECIDE, outcome=NOT_SAME, decided_by=stage.name, mins=tuple(mins))
            return Step(SCORE, stage=stage.name, mins=tuple(mins))
        mins.append((stage.name, low))
        if p.decides and stage.threshold not in limits:
            raise ValueError(f"policy {policy!r} has no threshold {stage.threshold!r}")
        if p.decides and low < limits[stage.threshold]:
            return Step(DECIDE, outcome=NOT_SAME, decided_by=stage.name, mins=tuple(mins))
    if not p.decides:
        return Step(RECORD, mins=tuple(mins))
    return Step(DECIDE, outcome=SAME, decided_by=p.stages[-1].name, mins=tuple(mins))


def decide(pipeline_name: str, scores: Scores, policy: str = ACTIVE) -> Step:
    """The decision stored scores make in pipeline `pipeline_name` (named
    explicitly, never assumed): `transition` by its other name, the entry
    point for recomputing decisions under a new policy (P7)."""
    return transition(pipeline_name, scores, policy)


def rank(step_mins: Mapping[str, float], pipeline_name: str) -> tuple[float, ...]:
    """How strongly a decision says "same", for choosing a listing's best match
    per other shop (P14): the stages' lower scores, last stage first (pplx,
    then H2O, for `match`)."""
    p = pipeline(pipeline_name)
    return tuple(step_mins.get(s.name, 0.0) for s in reversed(p.stages))
