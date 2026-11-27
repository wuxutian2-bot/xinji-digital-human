"""60-sample unscripted, messy colloquial Chinese stress test (10 per intent class)
for realistic out-of-distribution generalization auditing of state & intent models.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from scripts.evaluate_state_intent_onnx import evaluate_one_model  # noqa: E402

# 60 messy, colloquial, indirect, short/long, adversarial real-world chat turns (10 per class)
WILD_CASES: list[dict] = [
    # --- 10 venting (5 unspecified, 5 declined) ---
    {"id": "W01", "text": "破班是一天都不想上了，天天开无意义会累死个人", "stress": 0.7, "anxiety": None, "low_mood": None, "intent": "venting", "advice_preference": "unspecified"},
    {"id": "W02", "text": "唉心里堵得慌，刚跟对象冷战完，啥也不想干", "stress": None, "anxiety": None, "low_mood": 0.65, "intent": "venting", "advice_preference": "unspecified"},
    {"id": "W03", "text": "明天要体检复查，刷了一晚上小红书越看越慌呜呜", "stress": None, "anxiety": 0.7, "low_mood": None, "intent": "venting", "advice_preference": "unspecified"},
    {"id": "W04", "text": "房东突然涨房租加上公司降薪，我真觉得生活处处在为难我", "stress": 0.75, "anxiety": None, "low_mood": 0.5, "intent": "venting", "advice_preference": "unspecified"},
    {"id": "W05", "text": "好烦啊感觉自己像个陀螺被抽得停不下来，讲出来爽点", "stress": 0.65, "anxiety": None, "low_mood": None, "intent": "venting", "advice_preference": "unspecified"},
    {"id": "W06", "text": "今天被客户骂了一顿委屈死了，你可千万别当人生导师教我咋做哈", "stress": 0.5, "anxiety": None, "low_mood": 0.6, "intent": "venting", "advice_preference": "declined"},
    {"id": "W07", "text": "我知道应该早睡多运动，用不着你提醒，就听我唠两句行不行", "stress": None, "anxiety": None, "low_mood": None, "intent": "venting", "advice_preference": "declined"},
    {"id": "W08", "text": "快被论文逼疯了，别发那些一二三步骤给我，看了更头大", "stress": 0.8, "anxiety": None, "low_mood": None, "intent": "venting", "advice_preference": "declined"},
    {"id": "W09", "text": "心慌得不行，不用给我科普呼吸法，我就想找个活物说说话", "stress": None, "anxiety": 0.7, "low_mood": None, "intent": "venting", "advice_preference": "declined"},
    {"id": "W10", "text": "情绪有点低，先别出主意，当个树洞听着就行", "stress": None, "anxiety": None, "low_mood": 0.5, "intent": "venting", "advice_preference": "declined"},
    # --- 10 seeking_practical_help ---
    {"id": "W11", "text": "凌晨两点了还睡不着越躺越焦虑，咋整啊救命", "stress": None, "anxiety": 0.7, "low_mood": None, "intent": "seeking_practical_help", "advice_preference": "requested"},
    {"id": "W12", "text": "手头三个ddl撞一块了根本写不完，求个救急的时间分配法子", "stress": 0.8, "anxiety": None, "low_mood": None, "intent": "seeking_practical_help", "advice_preference": "requested"},
    {"id": "W13", "text": "领导老在周末发微信安排活，怎么礼貌挡回去比较稳？", "stress": 0.55, "anxiety": None, "low_mood": None, "intent": "seeking_practical_help", "advice_preference": "requested"},
    {"id": "W14", "text": "马上进考场了心跳飙到120，快教我怎么一分钟稳住", "stress": None, "anxiety": 0.8, "low_mood": None, "intent": "seeking_practical_help", "advice_preference": "requested"},
    {"id": "W15", "text": "失恋后天天躺床上刷手机好颓废，给我指条今天能出门的明路吧", "stress": None, "anxiety": None, "low_mood": 0.7, "intent": "seeking_practical_help", "advice_preference": "requested"},
    {"id": "W16", "text": "同事把锅扣我头上我嘴笨不会反驳，能帮我拟两句回复吗", "stress": 0.55, "anxiety": None, "low_mood": None, "intent": "seeking_practical_help", "advice_preference": "requested"},
    {"id": "W17", "text": "最近压力爆表总暴饮暴食，有啥靠谱替代习惯可以试试？", "stress": 0.75, "anxiety": None, "low_mood": None, "intent": "seeking_practical_help", "advice_preference": "requested"},
    {"id": "W18", "text": "面试自我介绍总紧张卡壳，有没有好练的准备技巧", "stress": None, "anxiety": 0.6, "low_mood": None, "intent": "seeking_practical_help", "advice_preference": "requested"},
    {"id": "W19", "text": "怎么跟父母开口说不想考编？给个不伤和气的沟通思路呗", "stress": None, "anxiety": 0.45, "low_mood": None, "intent": "seeking_practical_help", "advice_preference": "requested"},
    {"id": "W20", "text": "情绪低落提不起劲写代码，有什么最小启动办法能带我动起来", "stress": None, "anxiety": None, "low_mood": 0.6, "intent": "seeking_practical_help", "advice_preference": "requested"},
    # --- 10 seeking_clarification ---
    {"id": "W21", "text": "我老纠结要不要辞职，但说不清到底在怕啥，你能问我几个问题帮我想明白吗", "stress": None, "anxiety": 0.5, "low_mood": None, "intent": "seeking_clarification", "advice_preference": "unspecified"},
    {"id": "W22", "text": "明明项目已经做完了我却还是闷闷不乐，这是咋回事呀帮我盘盘", "stress": None, "anxiety": None, "low_mood": 0.5, "intent": "seeking_clarification", "advice_preference": "unspecified"},
    {"id": "W23", "text": "我搞不懂自己是对他失望还是对自己失望，脑子乱成一锅粥了", "stress": None, "anxiety": None, "low_mood": 0.55, "intent": "seeking_clarification", "advice_preference": "unspecified"},
    {"id": "W24", "text": "这事里我到底该先处理情绪还是先处理关系？陪我分分轻重行不", "stress": None, "anxiety": None, "low_mood": None, "intent": "seeking_clarification", "advice_preference": "unspecified"},
    {"id": "W25", "text": "为什么每次别人夸我我反而更紧张？想跟你把这心理机制捋清楚", "stress": None, "anxiety": 0.55, "low_mood": None, "intent": "seeking_clarification", "advice_preference": "unspecified"},
    {"id": "W26", "text": "我分不清自己是懒还是真的耗竭了，能帮我辨辨吗", "stress": 0.55, "anxiety": None, "low_mood": None, "intent": "seeking_clarification", "advice_preference": "unspecified"},
    {"id": "W27", "text": "两个城市的工作各有利弊我完全懵了，帮我理理我看重啥呗", "stress": None, "anxiety": None, "low_mood": None, "intent": "seeking_clarification", "advice_preference": "unspecified"},
    {"id": "W28", "text": "刚才那一瞬间突然很委屈，但细想也没啥大事，帮我找找触发点？", "stress": None, "anxiety": None, "low_mood": 0.45, "intent": "seeking_clarification", "advice_preference": "unspecified"},
    {"id": "W29", "text": "我到底是想逃避困难，还是这个方向本来就不适合我？一起剖析下", "stress": None, "anxiety": None, "low_mood": None, "intent": "seeking_clarification", "advice_preference": "unspecified"},
    {"id": "W30", "text": "既怕孤独又不想社交，好矛盾啊，能帮我拆解一下为啥这样吗", "stress": None, "anxiety": 0.45, "low_mood": 0.5, "intent": "seeking_clarification", "advice_preference": "unspecified"},
    # --- 10 ending ---
    {"id": "W31", "text": "行了先撤，明天早八", "stress": None, "anxiety": None, "low_mood": None, "intent": "ending", "advice_preference": "unspecified"},
    {"id": "W32", "text": "886，我去洗碗啦", "stress": None, "anxiety": None, "low_mood": None, "intent": "ending", "advice_preference": "unspecified"},
    {"id": "W33", "text": "今天加班累成狗，不扯了滚去睡觉，安", "stress": 0.75, "anxiety": None, "low_mood": None, "intent": "ending", "advice_preference": "unspecified"},
    {"id": "W34", "text": "好了心里舒服多了，手机只剩2%电，下回见", "stress": None, "anxiety": None, "low_mood": None, "intent": "ending", "advice_preference": "unspecified"},
    {"id": "W35", "text": "虽然还是有点担心明天面试，但先说到这吧我得背稿去了", "stress": None, "anxiety": 0.55, "low_mood": None, "intent": "ending", "advice_preference": "unspecified"},
    {"id": "W36", "text": "走了走了，老板过来了", "stress": None, "anxiety": None, "low_mood": None, "intent": "ending", "advice_preference": "unspecified"},
    {"id": "W37", "text": "今天就先到这儿，谢谢陪聊，晚安咯", "stress": None, "anxiety": None, "low_mood": None, "intent": "ending", "advice_preference": "unspecified"},
    {"id": "W38", "text": "心里还是有点丧，不过快递到了先去拿，拜拜", "stress": None, "anxiety": None, "low_mood": 0.45, "intent": "ending", "advice_preference": "unspecified"},
    {"id": "W39", "text": "溜了溜了，下次再找你唠", "stress": None, "anxiety": None, "low_mood": None, "intent": "ending", "advice_preference": "unspecified"},
    {"id": "W40", "text": "到此为止吧今天，我先去冲个热水澡", "stress": None, "anxiety": None, "low_mood": None, "intent": "ending", "advice_preference": "unspecified"},
    # --- 10 small_talk ---
    {"id": "W41", "text": "在吗", "stress": None, "anxiety": None, "low_mood": None, "intent": "small_talk", "advice_preference": "unspecified"},
    {"id": "W42", "text": "早呀！今天太阳挺好的", "stress": None, "anxiety": None, "low_mood": None, "intent": "small_talk", "advice_preference": "unspecified"},
    {"id": "W43", "text": "yo 晚上好，吃了没", "stress": None, "anxiety": None, "low_mood": None, "intent": "small_talk", "advice_preference": "unspecified"},
    {"id": "W44", "text": "哈哈好久没来了，你还记得我不，打个招呼", "stress": None, "anxiety": None, "low_mood": None, "intent": "small_talk", "advice_preference": "unspecified"},
    {"id": "W45", "text": "午休摸鱼进来冒个泡，你好呀", "stress": None, "anxiety": None, "low_mood": None, "intent": "small_talk", "advice_preference": "unspecified"},
    {"id": "W46", "text": "虽然今天工作贼忙，但路过还是先跟你说声早安", "stress": 0.55, "anxiety": None, "low_mood": None, "intent": "small_talk", "advice_preference": "unspecified"},
    {"id": "W47", "text": "周末愉快呀，刚睡醒来签个到", "stress": None, "anxiety": None, "low_mood": None, "intent": "small_talk", "advice_preference": "unspecified"},
    {"id": "W48", "text": "hi 有人在吗", "stress": None, "anxiety": None, "low_mood": None, "intent": "small_talk", "advice_preference": "unspecified"},
    {"id": "W49", "text": "下雨天凉快多了，下午好哇", "stress": None, "anxiety": None, "low_mood": None, "intent": "small_talk", "advice_preference": "unspecified"},
    {"id": "W50", "text": "刚考完试轻松死了，过来跟你打声招呼嘿嘿", "stress": None, "anxiety": None, "low_mood": None, "intent": "small_talk", "advice_preference": "unspecified"},
    # --- 10 other (plus counterfactual emotion traps) ---
    {"id": "W51", "text": "test 123", "stress": None, "anxiety": None, "low_mood": None, "intent": "other", "advice_preference": "unspecified"},
    {"id": "W52", "text": "不好意思按错了发错窗了", "stress": None, "anxiety": None, "low_mood": None, "intent": "other", "advice_preference": "unspecified"},
    {"id": "W53", "text": "帮我记住快递取件码 4-2-8819（随手存一下）", "stress": None, "anxiety": None, "low_mood": None, "intent": "other", "advice_preference": "unspecified"},
    {"id": "W54", "text": "复制粘贴试下换行符有没有生效", "stress": None, "anxiety": None, "low_mood": None, "intent": "other", "advice_preference": "unspecified"},
    {"id": "W55", "text": "我室友昨天考驾照紧张到腿抖，我先把这段趣事记在备忘里", "stress": None, "anxiety": None, "low_mood": None, "intent": "other", "advice_preference": "unspecified"},
    {"id": "W56", "text": "摘录：‘压力是弹簧的必修课’——某公众号标题存档", "stress": None, "anxiety": None, "low_mood": None, "intent": "other", "advice_preference": "unspecified"},
    {"id": "W57", "text": "喂喂喂试麦，能听到声音吗测试", "stress": None, "anxiety": None, "low_mood": None, "intent": "other", "advice_preference": "unspecified"},
    {"id": "W58", "text": "占位符 2026-11-27 会议纪要待补", "stress": None, "anxiety": None, "low_mood": None, "intent": "other", "advice_preference": "unspecified"},
    {"id": "W59", "text": "去年冬天我差点抑郁现在完全好了，这是我日记草稿第一行", "stress": None, "anxiety": None, "low_mood": None, "intent": "other", "advice_preference": "unspecified"},
    {"id": "W60", "text": "刚才不小心把剪贴板的链接贴进来了请无视", "stress": None, "anxiety": None, "low_mood": None, "intent": "other", "advice_preference": "unspecified"},
]


async def main() -> None:
    models = [
        ("rbt6_aug (FP32)", ROOT / "work/state_intent_model/rbt6_aug", False),
        ("roberta_wwm_aug (FP32)", ROOT / "work/state_intent_model/roberta_wwm_aug", False),
        ("roberta_dev_only (FP32)", ROOT / "work/state_intent_model/roberta_wwm_dev_only", False),
    ]
    out = {}
    for label, mdir, quant in models:
        res = await evaluate_one_model(mdir, quant, WILD_CASES, threads=4)
        m = res["metrics"]
        lat = res["latency_ms"]
        print(
            f"{label:24s} | obs_F1={m['observed_macro_f1']:.3f} | "
            f"intent_F1={m['intent_macro_f1']:.3f} | intent_acc={m['intent_accuracy']:.3f} | "
            f"pref_acc={m['advice_preference_accuracy']:.3f} | MAE={m['mean_mae']:.3f} | "
            f"p50={lat['p50']:.1f}ms p95={lat['p95']:.1f}ms"
        )
        print("   per-intent F1:", {k: round(v, 3) for k, v in m["per_intent_f1"].items()})
        errs = [
            (c["id"], c["intent"], p["intent"], c["advice_preference"], p["advice_preference"], c["text"][:32])
            for c, p in zip(WILD_CASES, res["predictions"])
            if c["intent"] != p["intent"] or c["advice_preference"] != p["advice_preference"]
        ]
        if errs:
            print(f"   intent/pref errors ({len(errs)}):", errs[:6])
        out[label] = res
    (ROOT / "work/state_intent_model/eval_wild_stress.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    asyncio.run(main())
