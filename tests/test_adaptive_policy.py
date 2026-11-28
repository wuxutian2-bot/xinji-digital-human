import unittest

from open_llm_vtuber.mental_health.adaptive_policy import (
    SupportActorCritic,
    apply_support_policy,
    context_key,
)
from open_llm_vtuber.mental_health.decision_coordinator import coordinate_decision
from open_llm_vtuber.mental_health.schemas import (
    DecisionContext,
    DecisionResult,
    PsychologicalState,
    SafetyCheckResult,
    StrategyDecision,
)


class SupportPolicyTests(unittest.TestCase):
    def test_critic_uses_the_observed_successor(self):
        state = context_key("unknown", False, "unspecified")
        successor = context_key("venting", False, "declined")
        terminal, continued = SupportActorCritic(), SupportActorCritic()
        for learner in (terminal, continued):
            learner.observe(successor, "empathize", 1)
        terminal.observe(state, "clarify", 1)
        continued.observe(state, "clarify", 1, successor)
        self.assertGreater(continued.q[state, "clarify"], terminal.q[state, "clarify"])
        self.assertGreater(
            continued.score(state, "clarify"), terminal.score(state, "clarify")
        )

    def test_review_repairs_an_inconsistent_or_uninvited_action_plan(self):
        ctx = DecisionContext(
            user_text="嗯",
            current_state=PsychologicalState(),
            safety=SafetyCheckResult(action="allow"),
        )
        for primary in ("supportive_listening", "collaborative_problem_solving"):
            proposed = DecisionResult(
                strategy=StrategyDecision(primary=primary, secondary="offer_small_step")
            )
            result = coordinate_decision(proposed, ctx)
            apply_support_policy(result, ctx, SupportActorCritic)
            self.assertEqual(result.trace.support_policy.review, "revised")
            self.assertEqual(result.strategy.primary, "supportive_listening")
            self.assertEqual(result.strategy.secondary, "reflect_feelings")
            self.assertEqual(result.trace.coordination.winner_role, "reviewer")

    def test_review_leaves_room_after_a_question_when_distress_is_strong(self):
        ctx = DecisionContext(
            user_text="我压力好大",
            current_state=PsychologicalState(
                emotion={"stress": 0.8}, observed_dimensions=["stress"]
            ),
            previous_strategy="reflect_and_clarify",
            safety=SafetyCheckResult(action="allow"),
        )
        result = coordinate_decision(DecisionResult(), ctx)
        apply_support_policy(result, ctx, SupportActorCritic)
        self.assertEqual(result.trace.support_policy.action, "empathize")
        self.assertEqual(result.trace.support_policy.review_reason, "ease_questioning")
        ctx.interaction_intent.primary = "seeking_clarification"
        result = coordinate_decision(DecisionResult(), ctx)
        apply_support_policy(result, ctx, SupportActorCritic)
        self.assertEqual(result.trace.support_policy.action, "clarify")

    def test_ablation_switches_disable_actor_or_reviewer_independently(self):
        ctx = DecisionContext(
            user_text="嗯",
            current_state=PsychologicalState(),
            safety=SafetyCheckResult(action="allow"),
        )
        proposed = DecisionResult(
            strategy=StrategyDecision(primary="collaborative_problem_solving", secondary="offer_small_step")
        )
        result = coordinate_decision(proposed, ctx)
        apply_support_policy(
            result, ctx, SupportActorCritic, enable_actor=False, enable_reviewer=False
        )
        self.assertEqual(result.strategy.primary, "collaborative_problem_solving")
        self.assertEqual(result.trace.support_policy.review, "accepted")
