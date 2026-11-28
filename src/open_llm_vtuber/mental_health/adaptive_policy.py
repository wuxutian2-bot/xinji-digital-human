"""Small, local actor–critic for ordinary support turns and a pre-generation reviewer."""

from collections import defaultdict
from math import exp

from .schemas import (
    AgentProposal,
    DecisionContext,
    DecisionResult,
    RiskLevel,
    SafetyAction,
    SupportAction,
    SupportPolicyTrace,
)


PLANS = {
    "empathize": ("supportive_listening", "reflect_feelings"),
    "clarify": ("reflect_and_clarify", "explore_context"),
    "follow_up": ("supportive_listening", "explore_context"),
    "small_step": ("collaborative_problem_solving", "offer_small_step"),
    "ground": ("validate_and_ground", "reflect_feelings"),
}
GUIDANCE = {
    "empathize": "Reflect what the user actually expressed. Leave space without a question or advice.",
    "clarify": "Acknowledge what you heard, then check at most one specific point you may have misunderstood.",
    "follow_up": "Acknowledge what the user shared, then invite them to say more with one optional, open question.",
    "small_step": "Acknowledge the user's concern before offering one optional, concrete step. Leave the choice to them.",
    "ground": "Validate the user's immediate experience with calm, concrete language. Leave room to pause.",
}


def plan_action(primary: str, secondary: str) -> SupportAction | None:
    if primary == "supportive_listening":
        return "follow_up" if secondary == "explore_context" else "empathize"
    if primary == "reflect_and_clarify":
        return "clarify"
    if primary == "collaborative_problem_solving":
        return "small_step"
    if primary == "validate_and_ground":
        return "ground"
    return None


def context_key(intent: str, strained: bool, preference: str) -> str:
    return f"{intent}/{int(strained)}/{preference}"


def allowed_actions(state: str):
    preference = state.rsplit("/", 1)[-1]
    if preference == "declined":
        return ("empathize",)
    if preference == "requested":
        return tuple(PLANS)
    return ("empathize", "clarify", "follow_up", "ground")


class SupportActorCritic:
    """Replay each current vote once. Shared logits transfer preferences between contexts."""

    def __init__(self):
        self.logits = defaultdict(float)
        self.q = defaultdict(float)
        self.rated_turns = 0

    def score(self, state, action):
        return self.logits[state, action] + self.logits["*", action]

    def distribution(self, state):
        actions = tuple(PLANS) if state == "*" else allowed_actions(state)
        scores = [
            self.logits[state, action] if state == "*" else self.score(state, action)
            for action in actions
        ]
        highest = max(scores)
        weights = [exp(score - highest) for score in scores]
        total = sum(weights)
        return {action: weight / total for action, weight in zip(actions, weights)}

    def value(self, state):
        return sum(
            probability * self.q[state, action]
            for action, probability in self.distribution(state).items()
        )

    def observe(self, state, action, reward, next_state=None):
        if action not in allowed_actions(state):
            return
        # Expected SARSA critic. A missing observed successor contributes no bootstrap.
        target = reward + (0.6 * self.value(next_state) if next_state else 0.0)
        # A pooled estimate lets feedback on an explicitly requested action inform
        # later free choices, even when the original turn had only one legal action.
        for key, actor_rate in ((state, 0.8), ("*", 0.4)):
            self.q[key, action] += 0.45 * (target - self.q[key, action])
            baseline = self.value(key)
            for candidate, probability in self.distribution(key).items():
                gradient = probability * (self.q[key, candidate] - baseline)
                self.logits[key, candidate] += actor_rate * gradient
        self.rated_turns += 1

    def choose(self, state, prior):
        # Deterministic deployment with a modest prior from the other agents.
        return max(
            allowed_actions(state),
            key=lambda action: self.score(state, action)
            + (0.25 if action == prior else 0),
        )


def review_support_plan(
    result: DecisionResult, action: SupportAction, state: str, context: DecisionContext
):
    """Validate the complete primary/secondary plan before it reaches dialogue."""
    original = (result.strategy.primary, result.strategy.secondary)
    reason = None
    if action not in allowed_actions(state):
        action = "empathize"
        reason = "advice_not_requested"
    elif (
        action in {"clarify", "follow_up"}
        and context.previous_strategy == "reflect_and_clarify"
        and context.current_state.emotion.peak() >= 0.7
        and context.interaction_intent.primary != "seeking_clarification"
        and context.interaction_intent.feedback != "unhelpful"
    ):
        # After a clarification, acknowledge strong distress before asking again.
        action = "empathize"
        reason = "ease_questioning"
    result.strategy.primary, result.strategy.secondary = PLANS[action]
    if original != PLANS[action] and reason is None:
        reason = "align_plan"
    return action, reason


def apply_support_policy(
    result: DecisionResult,
    context: DecisionContext,
    load_policy,
    *,
    carried_mode=False,
    enable_actor: bool = True,
    enable_reviewer: bool = True,
):
    trace = result.trace.coordination
    prior = plan_action(result.strategy.primary, result.strategy.secondary)
    if (
        prior is None
        or result.strategy.secondary
        in {"check_safety_and_support", "encourage_human_support"}
        or context.safety.action != SafetyAction.ALLOW
        or context.safety.risk_level != RiskLevel.LOW
        or context.current_state.risk_level != RiskLevel.LOW
        or context.protocol_control_detected
        or trace.winner_role == "safety"
    ):
        return
    intent = context.interaction_intent
    state = context_key(
        intent.primary,
        context.current_state.emotion.peak() >= 0.7,
        intent.advice_preference,
    )
    policy = load_policy() if enable_actor else SupportActorCritic()
    action = prior
    # Direct instructions and explicit repairs retain precedence over learned preferences.
    if (
        enable_actor
        and prior in allowed_actions(state)
        and policy.rated_turns
        and not (
            (intent.certainty == "explicit" and not carried_mode)
            or intent.advice_preference == "declined"
            or (
                intent.feedback == "unhelpful"
                and intent.feedback_source == "current_turn"
            )
        )
    ):
        action = policy.choose(state, prior)
    if action != prior:
        trace.winner_role = "actor"
        trace.reason_codes.append("learned_preference")
        trace.proposals.append(
            AgentProposal(
                role="actor",
                suggested_strategy=PLANS[action][0],
                evidence_codes=["learned_preference"],
            )
        )
        result.strategy.primary, result.strategy.secondary = PLANS[action]
    reason = None
    if enable_reviewer:
        action, reason = review_support_plan(result, action, state, context)
    if reason:
        trace.winner_role = "reviewer"
        trace.reason_codes.append("plan_revised")
        trace.proposals.append(
            AgentProposal(
                role="reviewer",
                suggested_strategy=result.strategy.primary,
                evidence_codes=["plan_revised"],
            )
        )
    trace.final_strategy = result.strategy.primary
    result.trace.support_policy = SupportPolicyTrace(
        action=action,
        context=state,
        rated_turns=policy.rated_turns,
        review="revised" if reason else "accepted",
        review_reason=reason,
    )
