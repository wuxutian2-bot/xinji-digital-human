"""Select a tentative question focus from the speaker's own current words."""

import re

from ..asr.acoustic import AcousticEvidence
from .schemas import ClarificationFocus, DecisionContext, RiskLevel, SafetyAction


# Prefer an explicitly expressed conflict over questioning a belief inside it.
_CUES: tuple[tuple[ClarificationFocus, re.Pattern], ...] = tuple(
    (focus, re.compile(pattern, re.I))
    for focus, pattern in (
        (
            "ambivalence",
            r"我(?:也|很|其实|一方面|既)?想[^。！？!?\n]{1,32}(?:但|却|可|又|另一方面)"
            r"[^。！？!?\n]{0,20}(?:不想|想(?:躲|逃|关掉|放弃|拖)|害怕|怕|担心|犹豫|不敢)"
            r"|\bi (?:want|would like) to\b[^.!?\n]{1,70}\bbut\b[^.!?\n]{0,35}"
            r"\b(?:afraid|scared|avoid|put it off|hesitat\w*|don't want|close it)\b",
        ),
        (
            "emotional_reasoning",
            r"我(?:这么|很|感觉|觉得)?(?:焦虑|紧张|害怕|不安)[^。！？!?\n]{0,16}"
            r"(?:说明|证明|所以.{0,4}(?:肯定|一定))"
            r"|\bi feel (?:anxious|scared|nervous)[^.!?\n]{0,18}(?:so .*must|that proves)\b",
        ),
        (
            "all_or_nothing",
            r"(?:只要|如果|要是|一旦)[^。！？!?\n]{0,16}(?:出错|犯错|错一个|不完美)"
            r"[^。！？!?\n]{0,12}就(?:是|算|等于|全|彻底).{0,4}(?:失败|白费|完了)"
            r"|(?:不完美|不是满分)就(?:是|等于|算)失败"
            r"|\bif (?:i|it)[^.!?\n]{0,25}(?:mistake|not perfect)[^.!?\n]{0,25}(?:failure|failed)\b",
        ),
        (
            "overgeneralization",
            r"我(?:总是|每次都|永远(?:都)?)(?:做不好|搞砸|失败|出错|不行)"
            r"|我从来(?:都)?(?:没|不)(?:做对|做好|成功)"
            r"|我(?:什么|什么事)都做不好|\bi (?:always (?:fail|mess up)|never get anything right)\b",
        ),
        (
            "assumed_judgment",
            r"(?:大家|别人|他们|同事|领导|老师)(?:肯定|一定|绝对|都得)(?:会)?"
            r"(?:看不起我|(?:觉得|认为|以为)我(?:能力)?(?:很差|太差|差劲|不行|不够好|没用|不靠谱|没能力))"
            r"|\b(?:everyone|they) must think i(?:'m| am) (?:incompetent|useless|a failure)\b",
        ),
        (
            "catastrophizing",
            r"(?:这次|这下)(?:肯定|一定|彻底|全|都){1,3}(?:完蛋了|完了)"
            r"|(?:我的(?:前途|人生|职业生涯)|我以后)(?:肯定|一定|彻底|全|都){0,3}(?:完了|没前途了)"
            r"|\b(?:my (?:career|future|life) is (?:over|ruined)|this will ruin everything)\b",
        ),
    )
)

_QUOTED_OR_REPORTED = re.compile(
    r'“[^”]*(?:”|$)|「[^」]*(?:」|$)|"[^"\n]*(?:"|$)|```[\s\S]*?(?:```|$)'
    r"|(?:朋友|同学|同事|他|她|角色)(?:跟我)?(?:说|写道)[^。！？!?\n]*"
    r"|\b(?:he|she|they|my friend) (?:said|wrote)\b[^.!?\n]*",
    re.I,
)


_DISOWNED = re.compile(
    r"(?:我(?:已经)?(?:不再|并不|不|从没)(?:认为|觉得|相信)|我以前(?:认为|觉得))[^。！？!?\n]*"
    r"|\bi (?:no longer|don't|used to) (?:think|believe)\b[^.!?\n]*",
    re.I,
)


def detect_focus(
    text: str, previous: ClarificationFocus | None = None
) -> ClarificationFocus | None:
    own_words = _DISOWNED.sub(" ", _QUOTED_OR_REPORTED.sub(" ", text))
    current = next((focus for focus, cue in _CUES if cue.search(own_words)), None)
    if current:
        return current
    # One adjacent answer can move the exercise forward. Neither follow-up
    # matches itself, and an unrelated turn drops the previous focus.
    if (
        previous in _CBT_QUESTIONS
        and previous != "review_evidence"
        and re.search(
            r"(?:当时|实际上|事实上|后来|其实)[^。！？\n]{0,16}(?:说|指出|批评|提醒|让我|要求|没.{0,3}反应)"
            r"|\b(?:actually|at the time)[^.!?\n]{0,30}\b(?:said|asked|pointed out)\b",
            own_words,
            re.I,
        )
    ):
        return "review_evidence"
    if previous == "ambivalence" and re.search(
        r"(?:我怕又|我担心的是|我犹豫是因为|我看重的是|让我犹豫的是)"
        r"|\b(?:what worries me is|i hesitate because|what matters to me is)\b",
        own_words,
        re.I,
    ):
        return "explore_reason"
    return None


_SEMANTIC_PROTOTYPES: dict[str, tuple[str, ...]] = {
    "ambivalence": (
        "我想改变可是又害怕犹豫拖延迈不出第一步",
        "既想主动沟通又担心搞僵不敢开口忍不住继续",
    ),
    "emotional_reasoning": (
        "我这么焦虑紧张发慌就说明肯定要出事选错了",
        "心里没底难受八成就是方案要被否考不好",
    ),
    "all_or_nothing": (
        "只要一处不完美没拿到第一就等于彻底失败全白费",
        "要么完美要么没意义中间名次白读了没有价值",
    ),
    "overgeneralization": (
        "我总是每次都搞砸从来没成功过干啥啥不行掉链子",
        "不管换哪个都一样以前这样以后肯定也做不好",
    ),
    "assumed_judgment": (
        "大家领导同事评委肯定觉得我太差劲没能力嫌弃我",
        "皱眉没人回复肯定认为我水平低问的问题蠢",
    ),
    "catastrophizing": (
        "这下彻底完蛋全盘皆输以后再也翻不了身毁于一旦",
        "如果挂科晚交整个学期毕业工作人生就全泡汤毁了",
    ),
    "none": (
        "今天实验数据图书馆排队天气下雨吃饭散步休息",
        "下周体测开题报告电脑清灰猫食欲不好加件外套",
    ),
}


def _ngrams(text: str) -> dict[str, float]:
    cleaned = re.sub(r"[\s，。！？、,.!?;；:：“”\"'（）()]+", "", text.lower())
    counts: dict[str, float] = {}
    for n in (2, 3):
        for i in range(max(0, len(cleaned) - n + 1)):
            g = cleaned[i : i + n]
            counts[g] = counts.get(g, 0.0) + 1.0
    norm = sum(v * v for v in counts.values()) ** 0.5
    if norm > 0:
        for k in counts:
            counts[k] /= norm
    return counts


_PROTO_VECS: dict[str, list[dict[str, float]]] = {
    label: [_ngrams(p) for p in texts]
    for label, texts in _SEMANTIC_PROTOTYPES.items()
}


def detect_focus_with_semantic_fallback(
    text: str,
    previous: ClarificationFocus | None = None,
    *,
    enable_semantic: bool = False,
    threshold: float = 0.09,
) -> ClarificationFocus | None:
    """Rule-first focus detection with optional zero-VRAM n-gram semantic fallback."""
    rule_hit = detect_focus(text, previous)
    if rule_hit is not None or not enable_semantic:
        return rule_hit
    own_words = _DISOWNED.sub(" ", _QUOTED_OR_REPORTED.sub(" ", text)).strip()
    if len(own_words) < 6:
        return None
    vec = _ngrams(own_words)
    if not vec:
        return None

    def sim(proto: dict[str, float]) -> float:
        return sum(val * proto.get(k, 0.0) for k, val in vec.items())

    scores = {
        label: max(sim(p) for p in pvecs)
        for label, pvecs in _PROTO_VECS.items()
    }
    none_score = scores.pop("none", 0.0)
    best_label = max(scores, key=scores.get)
    best_score = scores[best_label]
    if best_score >= threshold and (best_score - none_score) >= 0.02:
        return best_label  # type: ignore[return-value]
    return None


# Deliberately match a whole first-person reassurance. Reports, quotations,
# corrections, requests to stop, and unrelated uses of “没事” leave it alone.
_REASSURANCE = re.compile(
    r"(?:我?(?:真的|真|其实)?(?:没事儿?|没什么事儿?|还好|挺好的)|我很好)"
    r"(?:[，,。… .]*(?:不用担心我?|不用管我))?[。.!！ ]*"
)


def voice_check_in(
    text: str,
    acoustic: AcousticEvidence | None,
    visual_cue: str | None = None,
) -> bool:
    if not acoustic or not _REASSURANCE.fullmatch(text.strip()):
        return False
    if acoustic.event in {
        "bgm",
        "sing",
        "applause",
        "speech_noise",
        "nospeech",
        "laughter",
    }:
        return False
    negative_tag = acoustic.emotion in {"sad", "fearful"} or acoustic.event == "cry"
    slow_or_paused = (
        (acoustic.longest_pause_s or 0) >= 0.65
        or (acoustic.rate_ratio is not None and acoustic.rate_ratio <= 0.7)
    )
    visual_support = visual_cue in {"gaze_averted", "head_down", "low_energy"}
    # Fatigue-only slow speech (neutral emotion, speech event, no visual cue) does not trigger check-in.
    if not negative_tag and not (visual_support and slow_or_paused):
        return False
    return slow_or_paused


def apply_bounded_multimodal_nudge(
    state,
    acoustic: AcousticEvidence | None,
    visual_cue: str | None = None,
    *,
    enabled: bool = False,
    max_delta: float = 0.10,
):
    """Optional, bounded current-turn adjustment. Never escalates risk_level."""
    updated = state.model_copy(deep=True)
    if not enabled or not acoustic:
        return updated
    if acoustic.event in {"bgm", "sing", "applause", "speech_noise", "nospeech", "laughter"}:
        return updated
    delta = 0.0
    if acoustic.emotion in {"sad", "fearful"} or acoustic.event == "cry":
        delta += 0.06
    if (acoustic.longest_pause_s or 0) >= 0.65 or (
        acoustic.rate_ratio is not None and acoustic.rate_ratio <= 0.7
    ):
        delta += 0.04
    if visual_cue in {"gaze_averted", "head_down", "low_energy"}:
        delta += 0.03
    delta = min(max_delta, delta)
    if delta <= 0:
        return updated
    for dim in ("low_mood", "stress"):
        if dim in updated.observed_dimensions:
            val = getattr(updated.emotion, dim)
            if val is not None:
                setattr(updated.emotion, dim, round(min(1.0, val + delta), 4))
    return updated


def clarification_allowed(context: DecisionContext) -> bool:
    return (
        context.safety.action == SafetyAction.ALLOW
        and context.safety.risk_level == RiskLevel.LOW
        and context.current_state.risk_level == RiskLevel.LOW
        and not context.protocol_control_detected
        and context.interaction_intent.primary in {"unknown", "seeking_clarification"}
        and context.interaction_intent.advice_preference != "declined"
        and context.interaction_intent.feedback != "unhelpful"
    )


_CBT_QUESTIONS = {
    "review_evidence": "用户已经回答了上一问。承认实际发生的反馈，再邀请用户说说这些信息对原来的想法意味着什么。",
    "assumed_judgment": "区分别人实际说了或做了什么，以及用户担心别人怎么想。",
    "catastrophizing": "问用户最担心的具体后果，或有哪些迹象让这个后果显得可能。",
    "all_or_nothing": "探索用户如何判断成败，以及是否有介于两个极端之间的结果。",
    "overgeneralization": "从最近一次具体经历问起，了解这次与其他时候是否相同。",
    "emotional_reasoning": "承认感受是真实的，再探索除了这种感受，现场还有哪些线索。",
}

# Used only on focused turns when the model echoes the speaker, labels them,
# or fails to produce one usable question. Keep these specific to the cue.
_REPAIR = {
    "review_evidence": (
        "你说的是对方当时实际给出的反馈。把这点也考虑进去，你现在会怎样描述这次经历？",
        "That was the feedback you actually got. Taking that into account, how would you describe what happened now?",
    ),
    "explore_reason": (
        "听起来，这一点对你很重要。如果按你自己的节奏来，你最想照顾到什么？",
        "It sounds like that matters to you. If you went at your own pace, what would you most want to protect?",
    ),
    "assumed_judgment": (
        "听起来，你很在意他们怎么看你。当时对方说了什么，或是有什么反应，让你有这个印象？",
        "It sounds like their opinion matters to you. What did they say or do that gave you that impression?",
    ),
    "catastrophizing": (
        "想到事情可能发展到那一步，确实不好受。你现在最担心接下来会发生什么？",
        "That sounds like a frightening possibility. What are you most worried might happen next?",
    ),
    "all_or_nothing": (
        "听起来，这件事的成败对你很重要。假如有一处没做好，你会怎么评价其余的部分？",
        "It sounds like doing well matters to you. If one part went wrong, how would you judge the rest?",
    ),
    "overgeneralization": (
        "听起来，类似的经历让你很挫败。就拿最近那次来说，当时具体发生了什么？",
        "That sounds discouraging. Thinking of the most recent time, what happened?",
    ),
    "emotional_reasoning": (
        "那份不安听起来很真切。除了当时的感受，你还留意到了哪些线索？",
        "That feeling sounds very real. Besides the feeling itself, what else did you notice at the time?",
    ),
    "ambivalence": (
        "你有想开始的理由，也有让你犹豫的地方。你想先聊聊哪一面？",
        "Part of you wants to try, and part of you hesitates. Which side would you like to talk about first?",
    ),
}


def voice_check_in_reply(user_text: str) -> str:
    if "不用管我" in user_text:
        return "好，我给你留点空间。你想说的时候，我在。"
    return "好，我听到了。你想安静一会儿，还是希望我陪你聊聊？"


def repair_clarification(reply: str, user_text: str, focus: ClarificationFocus) -> str:
    reply = re.sub(r"<think>.*?(?:</think>|$)", "", reply, flags=re.S | re.I).strip()
    questions = re.findall(r"[^。！？.!?\n]*[？?]", reply)
    if len(questions) == 1:
        question = questions[0][:-1].strip()
        if (
            len(question) >= 8
            and question.casefold() not in user_text.casefold()
            and not re.search(
                r"认知扭曲|你这是灾难化|你应该|你(?:当时)?是不是(?:觉得|认为)"
                r"|you (?:should|must)\b|don't you think\b", reply, re.I
            )
            and not (
                focus in {"ambivalence", "explore_reason"}
                and re.search(r"(?:对吗|是吗|是吧|对吧|right)\s*[？?]", reply, re.I)
            )
        ):
            return reply
    if focus == "ambivalence":
        # For a short, direct statement retain both sides in the speaker's words.
        sides = re.fullmatch(
            r"我想([\u4e00-\u9fff]{1,20})[，,](?:可是|但是|可|但|却)([\u4e00-\u9fff]{2,28})[。！]?",
            user_text.strip(),
        )
        if sides:
            goal, hesitation = sides.groups()
            return f"你提到“想{goal}”，也提到“{hesitation}”。你想先聊聊哪一面？"
    chinese, english = _REPAIR[focus]
    return chinese if re.search(r"[\u4e00-\u9fff]", user_text) else english


def clarification_guidance(context: DecisionContext, strategy: str) -> str:
    if strategy != "reflect_and_clarify" or not clarification_allowed(context):
        return ""
    focus = context.clarification_focus
    if focus == "voice_check_in":
        return "\n接纳用户对自身状态的描述，给对方选择空间。不要推断隐瞒情绪。"
    if focus == "explore_reason":
        return (
            "\nMI 回应用户刚说出的理由或顾虑，尽量沿用对方的词。"
            "至多问一个问题，探索这反映了对方看重的什么；不用重复问想先谈哪一面。"
        )
    if focus == "ambivalence":
        return (
            "\nMI 双面反映：用用户自己的话简短说出想改变的理由和犹豫的一面。"
            "只问一个开放问题，邀请对方选择先谈哪一面或说说自己看重什么。"
            "如果对方已经回答，就顺着回答往下听，别重复提问。把选择留给对方，不劝服或制定计划。"
        )
    if focus in _CBT_QUESTIONS:
        return (
            "\nCBT 苏格拉底式提问：先接住感受，用对方原话核对当时闪过的想法。"
            + _CBT_QUESTIONS[focus]
            + "按已经谈到的内容只选一个具体问题。如果对方提供了事实或纠正你，"
            "承认它，再邀请对方用自己的话解释；不强求积极解读，不给人贴认知扭曲标签。"
        )
    if context.previous_strategy == "reflect_and_clarify":
        return (
            "\n如果用户在回答上一问，先回应新信息。接受真实发生的批评或纠正；"
            "对方说出想改变的理由时反映其看重的事。至多问一个相关问题；换话题就跟随新话题。"
        )
    return (
        "\n先确认用户想梳理的具体情境。若对方表达了对同一改变的矛盾，简短反映两面，"
        "让对方选谈哪一面；若对方提出困扰自己的判断，温和地询问当时观察到什么。"
        "线索不足时只澄清其原意，不推测想法，不给建议，每次至多问一个问题。"
    )
