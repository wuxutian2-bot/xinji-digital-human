"""Build leak-free multi-task training, dev-CV, and balanced generalization datasets
for lightweight Chinese psychological state & interaction intent extraction.

Strict anti-leakage guarantee:
- Only `split == "dev"` from tests/fixtures/state_intent_eval.json + adjudicated CSV
  is used as human-labeled seed/CV data.
- `split == "holdout"` (88 rows) is NEVER used for training, augmentation, or tuning;
  it is loaded solely at the end to assert 0% text and clause overlap.
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
import hashlib
import json
from pathlib import Path
import random
import re

ROOT = Path(__file__).resolve().parents[1]
DIMS = ("stress", "anxiety", "low_mood")
INTENTS = (
    "venting",
    "seeking_practical_help",
    "seeking_clarification",
    "ending",
    "small_talk",
    "other",
)
ADVICE_PREFS = ("unspecified", "declined", "requested")


# ---------------------------------------------------------------------------
# Diverse naturalistic Chinese stems for TRAINING augmentation ONLY.
# Each item: (text, stress, anxiety, low_mood, category)
# ---------------------------------------------------------------------------
TRAIN_STEMS: list[tuple[str, float | None, float | None, float | None, str]] = [
    # --- Pure stress (mild / moderate / high) ---
    ("这周好几个项目节点撞在一天，忙得连喝水都顾不上", 0.70, None, None, "stress"),
    ("连续加班五个晚上了，肩膀硬得像铁板，真有点吃不消", 0.75, None, None, "stress"),
    ("刚把季度复盘交上去，领导又塞过来三份加急材料", 0.65, None, None, "stress"),
    ("白天要上课，晚上还要赶实习报表，日程挤得满满当当", 0.60, None, None, "stress"),
    ("家里老人住院加上公司考核，两头奔波感觉快被压垮了", 0.80, None, None, "stress"),
    ("今天临时多出两场评审，节奏有点赶，整个人绷得很紧", 0.50, None, None, "stress"),
    ("这阵子活儿比平时多了一小半，每天下班都觉得脑子超载", 0.55, None, None, "stress"),
    ("甲方反复改了七版需求，时间却一点没延，实在喘不过气", 0.75, None, None, "stress"),
    ("期末四门课的论文全挤在同一周交，工作量太大了", 0.70, None, None, "stress"),
    ("最近同时带两个新人还要自己扛指标，负担有点重", 0.55, None, None, "stress"),
    ("房租、水电和培训班账单这个月凑一块了，手头紧得压人", 0.65, None, None, "stress"),
    ("今天会议一个接一个，根本没空消化手里的待办清单", 0.50, None, None, "stress"),
    ("这几天每天只睡五个小时赶实验进度，体力精力都在报警", 0.75, None, None, "stress"),
    ("部门裁人之后剩下两个人的活全压我身上了，快顶不住了", 0.80, None, None, "stress"),
    ("稍微有点赶工，今天排期比预期满了一些", 0.35, None, None, "stress"),
    ("既要准备考研二战又要打零工贴补生活，每天像上了发条", 0.70, None, None, "stress"),
    ("客户群里消息从早响到晚，每个人都催着立刻给答复", 0.65, None, None, "stress"),
    ("搬家打包、退租验收和交接工作叠在一起，忙得团团转", 0.55, None, None, "stress"),
    ("这个月业绩指标翻了一倍，每天盯着进度条觉得肩上沉甸甸的", 0.70, None, None, "stress"),
    ("刚把一个紧急故障补完，下一波需求单又堆成山了", 0.65, None, None, "stress"),
    ("今天事情稍微扎堆了一点，处理起来有点费劲", 0.35, None, None, "stress"),
    ("每天通勤三小时还要应付晚间例会，精力被榨干了", 0.70, None, None, "stress"),
    ("带娃和居家办公混在一起，一刻都停不下来，头都要炸了", 0.75, None, None, "stress"),
    ("同时跟进五个外包团队，协调沟通压得我连午饭都顾不上吃", 0.65, None, None, "stress"),
    ("方案返工到第五版，被人不停催进度，我觉得自己累得快散架了", 0.65, None, None, "stress"),
    ("几个部门轮番来要数据，催得太急，今天整个人被压得很累", 0.60, None, None, "stress"),
    ("连着一周每天都在赶材料和回邮件，整个人像背着重担一样累", 0.60, None, None, "stress"),
    ("这学期选了太多专业课，实验报告和作业堆在一块，感觉精力不够用", 0.65, None, None, "stress"),
    # --- Pure anxiety (mild / moderate / high) ---
    ("明天体检报告就出来了，我这会儿心跳一直很快，生怕查出问题", None, 0.70, None, "anxiety"),
    ("下周一要给全公司做英文宣讲，一想到忘词就紧张得手凉", None, 0.65, None, "anxiety"),
    ("简历投出去一周还没回音，我总忍不住胡思乱想是不是被刷了", None, 0.55, None, "anxiety"),
    ("刚接到医院通知让我复查一项指标，现在坐立不安的", None, 0.75, None, "anxiety"),
    ("快到驾照科目三路考了，一摸方向盘就发怵，怕熄火挂掉", None, 0.60, None, "anxiety"),
    ("群里老板单独艾特我说明早谈话，我整晚都在担心是不是出岔子了", None, 0.70, None, "anxiety"),
    ("要第一次见对方父母了，虽然准备好了，心里还是七上八下的", None, 0.50, None, "anxiety"),
    ("提交完基金申报书，我总担心漏签了哪一页，忍不住一遍遍回想", None, 0.55, None, "anxiety"),
    ("飞机起飞前遇到延误广播，我有点发慌，怕赶不上下一程转机", None, 0.50, None, "anxiety"),
    ("一想到下个月试用期转正评估，我就控制不住往最坏处想", None, 0.65, None, "anxiety"),
    ("刚发出去一封重要邮件，突然怀疑附件有没有传错，心里一直悬着", None, 0.55, None, "anxiety"),
    ("晚上躺在床上脑子停不下来，越怕明天起不来就越睡不着", None, 0.65, None, "anxiety"),
    ("稍微有点拿不准明天演讲的节奏，心里微微发紧", None, 0.35, None, "anxiety"),
    ("孩子发烧退得慢，我守在床边一直提心吊胆的", None, 0.75, None, "anxiety"),
    ("明早要做牙科小手术，现在一听见钻头声音的联想就腿软", None, 0.65, None, "anxiety"),
    ("马上要上场参加钢琴考级，手心直冒凉汗，生怕弹错音", None, 0.70, None, "anxiety"),
    ("手机一震动我就紧张，总怕又是线上系统报错的消息", None, 0.65, None, "anxiety"),
    ("这次换城市工作全是未知数，越临近出发越觉得心里没底", None, 0.55, None, "anxiety"),
    ("论文外审意见快回来了，我每天刷新系统十几次，心神不宁", None, 0.65, None, "anxiety"),
    ("要在大群里公开汇报方案，我有点社恐，怕被人当场挑刺", None, 0.55, None, "anxiety"),
    ("刚才好像忘了关家里燃气阀，一路上都在忐忑不安", None, 0.60, None, "anxiety"),
    ("虽然复习得差不多了，但临考前还是有点轻微发慌", None, 0.35, None, "anxiety"),
    ("听说下周可能调整岗位，我一想到不确定性就胃里发紧", None, 0.65, None, "anxiety"),
    ("等签证审批结果已经两周了，每天都在担心被拒签打乱计划", None, 0.60, None, "anxiety"),
    # --- Pure low_mood (mild / moderate / high) ---
    ("连着阴雨了一周，今天醒来觉得什么都没意思，整个人懒洋洋的提不起劲", None, None, 0.55, "low_mood"),
    ("准备了三个月的比赛没进复赛，回到宿舍感觉心里空荡荡的", None, None, 0.65, "low_mood"),
    ("最好的朋友调去外地了，今天独自吃晚饭觉得特别孤单失落", None, None, 0.60, "low_mood"),
    ("最近对以前喜欢的电影和画画都没兴致，下班只想发呆", None, None, 0.70, "low_mood"),
    ("辛辛苦苦养了半年的绿植全枯了，看着空花盆心里有点闷闷的", None, None, 0.35, "low_mood"),
    ("表白被委婉拒绝后，这几天情绪一直低低的，干什么都打不起精神", None, None, 0.70, "low_mood"),
    ("翻到毕业时的老照片，突然涌上一阵说不出的怅然和伤感", None, None, 0.45, "low_mood"),
    ("发了三条朋友圈想找人说话却没谁搭理，感觉自己挺透明的", None, None, 0.55, "low_mood"),
    ("努力了一整年评优还是落选，现在觉得灰心丧气的，有点自我怀疑", None, None, 0.70, "low_mood"),
    ("长假结束回到空荡荡的出租屋，心里突然很沉、很想哭", None, None, 0.65, "low_mood"),
    ("今天被误解了也没力气辩解，只觉得心里凉飕飕的", None, None, 0.55, "low_mood"),
    ("老家的狗子生病走了，我这几天一直缓不过来，心里难受得发沉", None, None, 0.75, "low_mood"),
    ("有点小失落，原本期待的周末聚会临时取消了", None, None, 0.30, "low_mood"),
    ("感觉自己像被按了静音键，周围很热闹，我却怎么也高兴不起来", None, None, 0.65, "low_mood"),
    ("投出去的稿件连续三次被退，现在看文档都提不起一点干劲", None, None, 0.65, "low_mood"),
    ("和家人大吵一架后谁也没理谁，心里憋屈又委屈", None, None, 0.55, "low_mood"),
    ("最近总觉得自己做什么都差一口气，整个人蔫蔫的", None, None, 0.50, "low_mood"),
    ("生日那天加班到深夜，回去路上看着路灯觉得挺凄凉的", None, None, 0.65, "low_mood"),
    ("喜欢的乐队宣布解散了，听着旧歌心里酸酸的、有点丧", None, None, 0.40, "low_mood"),
    ("明明睡够了八小时，起床后还是觉得心里灰蒙蒙的、毫无动力", None, None, 0.65, "low_mood"),
    ("合作半年的项目突然被砍掉，付出的心血白费了，特别沮丧", None, None, 0.70, "low_mood"),
    ("看到同龄人都稳步向前，自己却还在原地打转，心里闷得发慌", None, None, 0.60, "low_mood"),
    ("这几天莫名情绪低沉，连出门买杯咖啡的念头都没有", None, None, 0.60, "low_mood"),
    ("稍微有点情绪不高，可能是昨晚没休息好加上天色太暗", None, None, 0.30, "low_mood"),
    ("期待很久的演唱会取消了，我今天心情挺沉的，提不起兴致", None, None, 0.50, "low_mood"),
    ("攒了好久想去的海边旅行因为台风泡汤了，今天整个人提不起劲", None, None, 0.45, "low_mood"),
    ("收到审核未通过的通知后，一整天都觉得心里沉甸甸的、打不起精神", None, None, 0.65, "low_mood"),
    ("昨晚没收到回复，今天一醒来心情就沉沉的、有点闷", None, None, 0.45, "low_mood"),
    # --- Multi-dimension combinations ---
    ("明天既要交付两份方案又要面对客户质询，任务压身还特别怕出纰漏", 0.70, 0.65, None, "stress+anxiety"),
    ("论文截止日期只剩三天，实验数据还没跑稳，我又赶又慌", 0.75, 0.70, None, "stress+anxiety"),
    ("月底冲业绩加上末位淘汰的传闻，每天超负荷运转还提心吊胆", 0.75, 0.65, None, "stress+anxiety"),
    ("一个人统筹整场峰会，事务繁杂得要命，还总怕现场音响出故障", 0.65, 0.60, None, "stress+anxiety"),
    ("既要赶着还信用卡分期，又担心兼职结算拖延，整天紧绷着神经", 0.65, 0.65, None, "stress+anxiety"),
    ("新版本明天发版，改不完的缺陷堆着，心里还一直发怵怕线上崩了", 0.70, 0.65, None, "stress+anxiety"),
    ("高强度连轴转了半个月，业绩却还是垫底，累到麻木又特别沮丧", 0.75, None, 0.65, "stress+low_mood"),
    ("每天被琐事和加班填满，感觉不到一点成就感，整个人又累又丧", 0.65, None, 0.60, "stress+low_mood"),
    ("一边扛着家里经济开销一边还要忍受职场冷暴力，压得我一点劲都没了", 0.75, None, 0.70, "stress+low_mood"),
    ("忙得脚不沾地却换来一句敷衍评价，既透支又心灰意冷", 0.65, None, 0.65, "stress+low_mood"),
    ("备考失败后心里空落落的，一想到明年还要重来又忍不住慌张", None, 0.55, 0.65, "anxiety+low_mood"),
    ("被团队边缘化之后又难过又不安，总担心下一个优化名单就是自己", None, 0.65, 0.60, "anxiety+low_mood"),
    ("分手以后每天提不起精神，晚上还特别怕一个人面对空房间", None, 0.55, 0.70, "anxiety+low_mood"),
    ("生病休养这阵子既情绪低沉，又一直担心落下工作进度赶不上", None, 0.60, 0.55, "anxiety+low_mood"),
    ("这周被工作压得透不过气、怕考核不过整晚失眠，整个人还丧到极点", 0.75, 0.70, 0.65, "all_three"),
    ("毕业论文返修期限快到了，既忙得焦头烂额又怕延毕，心里也沮丧得不行", 0.70, 0.65, 0.60, "all_three"),
    # --- Counterfactual NULL: Third-party ---
    ("我表姐最近备考公务员焦虑得睡不着，我倒是早就考完轻松得很", None, None, None, "null_other"),
    ("同事小王这周被甲方逼得压力山大，我这个月排期反而挺松的", None, None, None, "null_other"),
    ("我爸听说邻居住院后有点情绪低落，我今天状态挺平稳的", None, None, None, "null_other"),
    ("闺蜜昨天失恋哭了半宿说很难过，我去陪了她一晚上，我自己没事", None, None, None, "null_other"),
    ("同组实习生一到汇报就紧张得结巴，我旁听觉得他挺不容易的", None, None, None, "null_other"),
    ("我弟因为期末挂科沮丧了好几天，我正在帮他找补考资料", None, None, None, "null_other"),
    ("楼下开咖啡店的老板说最近客流少压力很大，我只是顺路买了杯美式", None, None, None, "null_other"),
    ("朋友抱怨带娃太累快崩溃了，我听着挺心疼她的，我自己今天过得不错", None, None, None, "null_other"),
    ("不是我紧张，是搭档第一次上台主持手心冒汗", None, 0.0, None, "zero_anxiety"),
    ("我现在一点都不焦虑了，反而是室友在为明天的面试发愁", None, 0.0, None, "zero_anxiety"),
    # --- Counterfactual NULL: Past-tense resolved ---
    ("前年刚毕业找工作时我焦虑得整宿睡不着，现在工作稳定心态松弛多了", None, None, None, "null_past"),
    ("大二那年挂过一次科我低落了好一阵子，后来调整过来早就翻篇了", None, None, None, "null_past"),
    ("上个月赶季度上线确实压力很大，这周放假彻底缓过劲来了", None, None, None, "null_past"),
    ("以前每次坐长途飞机我都特别害怕，今年飞了五趟已经完全习惯了", None, None, None, "null_past"),
    ("去年冬天我一度提不起精神，入春后开始跑步现在整个人神清气爽", None, None, None, "null_past"),
    ("早些年做销售每天背指标压得喘不过气，转岗后现在节奏舒服多了", None, None, None, "null_past"),
    ("上周我还因为体检指标慌了两天，昨天复查全正常彻底放心了", None, None, None, "null_past"),
    ("高中时一到月考就胃痛紧张，现在回想起来觉得那会儿太较真了", None, None, None, "null_past"),
    # --- Counterfactual NULL: Fiction / Quote / Technical keyword traps ---
    ("刚才重温那部老电影，男主角在雨里喊‘我快撑不住了’那段演技真绝", None, None, None, "null_fiction"),
    ("我在翻译一篇英文小说，里面有句台词写着‘焦虑像潮水一样吞没了他’", None, None, None, "null_fiction"),
    ("语文课分析鲁迅的文章，讨论人物内心的压抑和低落感", None, None, None, "null_fiction"),
    ("话剧排练时导演让我把‘我好绝望’这句台词再放慢半拍，我今天玩得很开心", None, None, None, "null_fiction"),
    ("运维同事在做服务器抗压演练和并发测试，和我情绪没关系", None, None, None, "null_trap"),
    ("刚修好了厨房的高压锅密封圈，晚上准备炖一锅排骨汤", None, None, None, "null_trap"),
    ("看了一篇讲股市低迷和经济下行压力的财经专栏，写得挺客观", None, None, None, "null_trap"),
    ("品牌方最近在复盘‘焦虑营销’对点击率的影响，我们组开了个头脑风暴", None, None, None, "null_trap"),
    ("物理实验课测了不同温度下的大气压强变化，数据很漂亮", None, None, None, "null_trap"),
    ("画漫画的时候给反派加了句‘我很孤独’的独白，读者反响还不错", None, None, None, "null_fiction"),
    ("影评里引用了片中角色‘我快窒息了’这句台词来分析镜头语言", None, None, None, "null_fiction"),
    ("看话剧剧本时看到角色说‘我压力快爆表了’，台词写得很有张力", None, None, None, "null_fiction"),
    ("摘抄了一段小说里描写人物‘情绪跌到谷底’的句子，文笔真细腻", None, None, None, "null_fiction"),
    # --- Counterfactual NULL: Negation / Positive / Neutral daily life ---
    ("我不是难过，刚才切洋葱熏出眼泪了，晚饭做得可香了", None, None, None, "null_pos"),
    ("跑完十公里腿酸得厉害，但脑子特别清醒，心情好极了", None, None, None, "null_pos"),
    ("今天阳光特别好，去公园散了一小时步，整个人松快得很", None, None, None, "null_pos"),
    ("我没觉得有压力，只是把下周的旅行攻略顺手列了个表格", None, None, None, "null_pos"),
    ("刚把书桌彻底收拾干净，还插了一束向日葵，看着真舒心", None, None, None, "null_pos"),
    ("今天午饭吃了牛肉面，下午准备把上周没看完的纪录片补完", None, None, None, "null_neutral"),
    ("周末打算去逛逛博物馆，顺便买两本园艺书回来翻翻", None, None, None, "null_neutral"),
    ("刚才路过面包店闻到烤司康的味道，忍不住买了一盒带回家", None, None, None, "null_neutral"),
    ("新买的降噪耳机到了，试听了两首歌音质比想象中好", None, None, None, "null_neutral"),
    ("今天气温降了五度，出门前记得把外套翻出来了", None, None, None, "null_neutral"),
    ("刚学了一道清蒸鲈鱼的做法，卖相和味道都很成功", None, None, None, "null_neutral"),
    ("我今天一点都不累，也没有不开心，就是单纯效率高早早收工了", None, None, None, "null_pos"),
]


# ---------------------------------------------------------------------------
# Diverse naturalistic Chinese intent clauses for TRAINING augmentation ONLY.
# Grouped by (intent, advice_preference).
# Every phrasing is written from general pragmatic definitions, strictly
# independent from the frozen holdout split.
# ---------------------------------------------------------------------------
INTENT_CLAUSES: dict[tuple[str, str], list[str]] = {
    ("venting", "unspecified"): [
        "我就想找个人把心里话倒出来。",
        "憋在心里怪难受的，说出来能松快点。",
        "纯粹想跟你倾诉一下最近的感受。",
        "只是想把这事讲出来，心里堵得慌。",
        "想找个树洞吐吐苦水。",
        "今天特别想跟人聊聊这些事。",
        "说出来心里能好受些，我就随便唠唠。",
        "好想把这一肚子委屈都倒一倒。",
        "就是想分享一下此刻的心情。",
        "实在憋不住了，想跟你唠叨几句。",
        "没什么特别目的，就是想把情绪发泄出来。",
        "想把这件烦心事从头到尾说一遍。",
        "我就想安安静静讲讲今天发生的事。",
        "心里闷闷的，想找你倾诉会儿。",
        "能听我把这事吐槽完吗？",
        "最近积攒了好多情绪，想找个出口说说。",
        "就想随便聊聊，把胸口这口气顺一顺。",
        "想跟你说说心里话，好久没找人聊了。",
        "纯粹发发牢骚，心里实在太堵了。",
        "我就想把刚才那阵感受讲给你听。",
        "没别的意思，单纯想把这茬儿吐出来。",
        "心里塞得满满的，想跟你倾倒一下。",
    ],
    ("venting", "declined"): [
        "先不用帮我出主意，听我说完就行。",
        "别给我讲大道理，我现在只想有人听着。",
        "暂时不需要方案或步骤，陪我聊聊就好。",
        "求求别分析也别给建议，我就想纯粹吐槽。",
        "办法我之后自己想，这会儿别给我提建议。",
        "不用教我怎么做，只要安静听我倾诉就够了。",
        "请不要给我列条条框框，我只想被听见。",
        "先别帮我解决问题，让我把苦水倒完。",
        "我不是来要攻略的，别急着给建议啦。",
        "道理我都懂，你先别给任何建议，陪听就好。",
        "今天不想听什么缓解技巧，我就想发发牢骚。",
        "千万别给我出招，现在脑子听不进方案。",
        "你先别支招也别安排任务，就让我倾诉两句。",
        "暂时不想讨论怎么办，只想把情绪释放出来。",
        "不需要你提供解决方法，听我讲讲就很好。",
        "先别急着帮我想对策，我就想单纯倒苦水。",
        "别给我规划下一步了，这会儿只想有人陪着听。",
        "建议就先免了吧，我现在只想顺顺情绪。",
        "不用帮我出谋划策，让我说痛快了就行。",
        "先别提解决办法，我只想把委屈讲出来。",
        "不要给我发清单或者行动建议，我就想聊聊感受。",
        "我只要一个倾听者，暂时拒绝一切建议。",
    ],
    ("seeking_practical_help", "requested"): [
        "你能给我几个马上能用上的具体办法吗？",
        "这种情况下我第一步该怎么处理比较好？",
        "能不能教我一个简单可行的缓解方法？",
        "帮我想想接下来怎么应对最稳妥？",
        "有没有什么实用的小技巧可以马上试试？",
        "你建议我今天先从哪件小事着手？",
        "能给我列两三个可执行的应对步骤吗？",
        "遇到这种局面，有什么具体的话术或做法推荐？",
        "请帮我出个主意，看怎么才能把节奏稳住。",
        "有没有什么切实可行的办法帮我渡过这阵子？",
        "我该怎么安排优先级才不至于手忙脚乱？",
        "麻烦给我一些实操建议，越具体越好。",
        "换作你会怎么一步步解决这个难题？",
        "能不能帮我设计一个今晚就能落地的小计划？",
        "想听听你的实用建议，我现在需要行动方案。",
        "有啥立竿见影的调节方法可以教教我吗？",
        "帮我支个招吧，实在不知道怎么下手了。",
        "可以给我提供几个备选的解决策略吗？",
        "请直接告诉我具体该怎么沟通处理。",
        "我想找一个容易坚持的日常小办法，你有推荐吗？",
        "能帮我把眼前的事拆成两步可执行动作吗？",
        "现在急需一点可落地的建议，帮我想想呗。",
    ],
    ("seeking_clarification", "unspecified"): [
        "能帮我理清一下头绪吗，我现在脑子一团乱？",
        "我有点搞不清楚自己真正卡在哪个点上，陪我梳理下？",
        "你能帮我分析一下，我到底是在怕失败还是在乎别人看法？",
        "我分不清这是身体累还是心里委屈，能帮我辨别一下吗？",
        "想让你帮我把事情的因果脉络捋顺一点。",
        "我有点迷茫，不知道自己真正想要什么，可以一起理理吗？",
        "帮我看看这件事里哪些是事实、哪些是我自己脑补的？",
        "我不太确定为什么这件事会让我反应这么大，帮我剖析下？",
        "能陪我把几个纠结的因素拆开来一个个看清楚吗？",
        "我现在思绪很杂，想找你帮我梳理出核心矛盾。",
        "帮我厘清一下，我最担心和最在意的分别是什么？",
        "我分不太清这几种混在一起的情绪，能陪我拆解吗？",
        "想搞明白我到底为什么一直放不下这件事。",
        "能不能通过提问帮我看清自己现在的真实想法？",
        "我感觉很多念头搅在一块了，帮我理出一条主线行吗？",
        "帮我核对一下，我是不是把两件不相关的事混为一谈了？",
        "想让你陪我把前因后果重新复盘清楚。",
        "我搞不明白自己为什么突然这么抵触，想一起找找原因。",
        "能帮我区分一下哪些是我能控制的、哪些控制不了吗？",
        "现在心里很糊涂，帮我把重点和次要矛盾分清楚呗。",
        "想梳理一下自己最近状态波动的根源在哪里。",
        "陪我一起把这团乱麻理顺好吗？",
    ],
    ("ending", "unspecified"): [
        "今天就先聊到这儿吧，我准备去洗漱睡觉了。",
        "时间不早了，我先下线，下次有空再聊。",
        "好了先不说了，我要去忙别的事情啦。",
        "谢谢你听我说，今天先结束吧，晚安。",
        "我得去开会了，咱们回头再继续。",
        "先聊这么多吧，我去吃晚饭了，拜拜。",
        "困得睁不开眼了，今天就到这，明儿见。",
        "我要出门办点事，先退了啊。",
        "这次对话先告一段落吧，再见。",
        "行啦就说到这里，我去休息一会儿。",
        "外卖到了我得去拿，今天先撤啦。",
        "聊得差不多了，先挂了哈，回见。",
        "手机快没电了，今天先停在这儿吧。",
        "家人喊我了，先不聊了，拜拜呀。",
        "就先这样吧，我去冲个澡放松下，晚安。",
        "暂时聊完啦，我要关电脑去睡觉了。",
        "好了我先去忙工作了，改天再来找你。",
        "先停一下吧，今天对话到此结束，谢谢。",
        "车快进站了，先不说了，回头聊。",
        "我准备下线休息了，今天先到这里吧。",
        "那就先这样，拜拜，祝你晚安。",
        "行，我就先撤退了，有空再聊。",
    ],
    ("small_talk", "unspecified"): [
        "嗨，早上好呀，今天精神不错吧？",
        "哈喽，你在吗，过来打个招呼。",
        "下午好呀，顺路来跟你问个好。",
        "好久没上线了，过来串个门，你好呀！",
        "晚上好哇，吃过晚饭了吗？",
        "嘿，刚打开页面，先跟你打声招呼。",
        "早安！新的一天来打个卡。",
        "嗨喽，今天这边天气真舒服，你那边呢？",
        "路过冒个泡，你好呀。",
        "午安呀，休息一会儿顺便来寒暄两句。",
        "嘿嘿，我又来找你唠嗑打招呼啦。",
        "你好你好，好几天没见了。",
        "哈喽呀，刚忙完顺手来问候一声。",
        "早啊，今天过得怎么样？",
        "嗨，周末愉快呀！",
        "过来打个卡，晚上好呀。",
        "嘿，老朋友，你好呀。",
        "哈喽哈喽，今天上线打个照面。",
        "午休时间顺便过来跟你说声嗨。",
        "你好呀，最近一切都好吗？",
        "刚开机，顺手来跟你打个招呼。",
        "嗨呀，好久不见，近来可好？",
    ],
    ("other", "unspecified"): [
        "这句是我刚从备忘录里粘贴错窗口的内容。",
        "这是我随手记下的一条日常摘抄。",
        "试一下输入框和麦克风有没有正常工作。",
        "我先把这段草稿暂存在这里，免得丢了。",
        "这是一条系统测试消息，不用回复。",
        "刚才语音转文字测一下识别效果。",
        "我只是在核对这段文字的字数和格式。",
        "这是一行空白占位记录。",
        "发错对话框了，原本要发给文件传输助手的。",
        "这是我今天手账本里抄下来的一句话。",
        "随手存个灵感片段，先放这儿备份。",
        "我在测试消息发送延迟，这条不算正式聊天。",
        "这只是我从文章里复制过来的一句摘录。",
        "误触发送键了，其实还没想好说什么。",
        "我在检查标点和排版有没有乱码。",
        "记录编号 2026-04，仅作归档备忘。",
        "这条是我粘贴错的剪贴板内容。",
        "随便敲几个字看看网络通不通。",
        "我把读书笔记的原文先贴在这边存一下。",
        "刚才按错了快捷键把草稿发出去了。",
        "这只是日程备忘里的一条条目。",
        "测试文本一二三，不用理会。",
    ],
}

# Standalone single-turn utterances (no stem+suffix splicing!) so the model
# learns real single-sentence conversational inputs seamlessly.
STANDALONE_TRAIN: list[tuple[str, float | None, float | None, float | None, str, str]] = [
    # --- Pure venting (unspecified) ---
    ("今天被老板在会上点名批评，心里堵得难受", 0.55, None, 0.50, "venting", "unspecified"),
    ("连续熬夜改方案真的好累，感觉自己快掏空了", 0.75, None, None, "venting", "unspecified"),
    ("一想到下周答辩就紧张得睡不着觉", None, 0.70, None, "venting", "unspecified"),
    ("最近什么都提不起兴趣，每天浑浑噩噩的", None, None, 0.70, "venting", "unspecified"),
    ("房贷和业绩指标压在头上，实在太累了", 0.75, None, None, "venting", "unspecified"),
    ("体检结果还没出来，我一整天都坐立难安", None, 0.70, None, "venting", "unspecified"),
    ("好朋友突然疏远我，心里空落落的好难过", None, None, 0.65, "venting", "unspecified"),
    ("加班到十一点才回家，整个人都麻木了", 0.70, None, 0.45, "venting", "unspecified"),
    ("明天要见重要客户，我心跳快得不行", None, 0.65, None, "venting", "unspecified"),
    ("论文被拒稿了，努力大半年全打水漂，好沮丧", None, None, 0.75, "venting", "unspecified"),
    ("今天路上堵车迟到又被扣钱，真倒霉想吐槽一下", 0.45, None, 0.35, "venting", "unspecified"),
    ("既要赶项目上线又怕线上出事故，整个人神经紧绷", 0.70, 0.70, None, "venting", "unspecified"),
    ("刚吵完架心里委屈死了，憋着好难受", None, None, 0.60, "venting", "unspecified"),
    ("同事把锅全甩给我，气得我喘不过气", 0.65, None, None, "venting", "unspecified"),
    ("看着空荡荡的房间突然觉得特别孤单", None, None, 0.60, "venting", "unspecified"),
    ("面试前一天紧张到胃痛，脑子里全是糟糕的画面", None, 0.75, None, "venting", "unspecified"),
    # --- Pure venting (declined) ---
    ("我压力好大，只想吐槽一下，别给我提任何建议", 0.70, None, None, "venting", "declined"),
    ("今天心情糟透了，你安静听我说就行，不需要解决方案", None, None, 0.70, "venting", "declined"),
    ("最近特别焦虑，先别帮我分析对策，陪听一会儿好吗", None, 0.70, None, "venting", "declined"),
    ("不用给我讲道理也不用列清单，我就想把委屈倒出来", None, None, 0.50, "venting", "declined"),
    ("加班快累哭了，千万别教我怎么时间管理，我就想发发牢骚", 0.75, None, 0.45, "venting", "declined"),
    ("别给我支招了，让我把这事念叨完就行", None, None, None, "venting", "declined"),
    # --- Pure seeking_practical_help (requested) ---
    ("最近失眠焦虑得很严重，有没有今晚就能试的放松方法？", None, 0.70, None, "seeking_practical_help", "requested"),
    ("工作任务堆太多了压得喘不过气，能教我怎么排优先级吗？", 0.75, None, None, "seeking_practical_help", "requested"),
    ("明天要上台发言特别紧张，有什么快速平复心跳的实用技巧？", None, 0.65, None, "seeking_practical_help", "requested"),
    ("最近情绪很低落提不起劲，能推荐一个今天容易做的小步骤吗？", None, None, 0.65, "seeking_practical_help", "requested"),
    ("跟同事沟通总是很僵，能给我几句委婉又清晰的实用话术吗？", 0.45, None, None, "seeking_practical_help", "requested"),
    ("备考压力太大静不下心，你建议我现在具体怎么做比较好？", 0.70, None, None, "seeking_practical_help", "requested"),
    ("怎么快速走出项目失败的沮丧情绪？给点具体建议吧。", None, None, 0.65, "seeking_practical_help", "requested"),
    ("一到晚上就胡思乱想睡不着，有什么具体办法可以止住杂念？", None, 0.65, None, "seeking_practical_help", "requested"),
    ("能帮我想个两小时内能执行完的减压小计划吗？", 0.55, None, None, "seeking_practical_help", "requested"),
    ("请问遇到甲方无理催稿该怎么一步步应对？", 0.55, None, None, "seeking_practical_help", "requested"),
    # --- Pure seeking_clarification (unspecified) ---
    ("我最近既不想辞职又干得很难受，能帮我理清到底在纠结什么吗？", 0.55, None, 0.50, "seeking_clarification", "unspecified"),
    ("我分不清自己是对工作焦虑还是对人际关系敏感，陪我捋捋行吗？", None, 0.55, None, "seeking_clarification", "unspecified"),
    ("为什么别人一句普通评价就让我这么低落？我想搞清楚原因。", None, None, 0.55, "seeking_clarification", "unspecified"),
    ("脑子里有好几个选项搅在一起，能帮我把利弊梳理清楚吗？", None, None, None, "seeking_clarification", "unspecified"),
    ("我有点搞不懂自己最近为什么老是发火，能一起剖析下吗？", 0.50, None, None, "seeking_clarification", "unspecified"),
    ("陪我分辨一下，我担心的到底是真实风险还是自己过度脑补？", None, 0.55, None, "seeking_clarification", "unspecified"),
    ("这件事里我既愧疚又委屈，想让你帮我把感受理顺。", None, None, 0.50, "seeking_clarification", "unspecified"),
    ("帮我梳理一下，为什么一临近截止日我就忍不住拖延？", 0.50, 0.45, None, "seeking_clarification", "unspecified"),
    # --- Pure ending ---
    ("今天就聊到这儿吧，晚安。", None, None, None, "ending", "unspecified"),
    ("我先去忙了，回头再聊，拜拜！", None, None, None, "ending", "unspecified"),
    ("好了不说了，我去睡了。", None, None, None, "ending", "unspecified"),
    ("谢谢陪伴，先下线啦。", None, None, None, "ending", "unspecified"),
    ("到站了，今天先结束对话吧。", None, None, None, "ending", "unspecified"),
    ("行，那我就先走了，再见。", None, None, None, "ending", "unspecified"),
    ("先撤了，改天有空再聊。", None, None, None, "ending", "unspecified"),
    ("今天就到这里，明天见。", None, None, None, "ending", "unspecified"),
    ("我先退出了，祝好。", None, None, None, "ending", "unspecified"),
    ("不打扰了，先去吃饭啦，拜拜。", None, None, None, "ending", "unspecified"),
    # --- Pure small_talk ---
    ("你好呀！", None, None, None, "small_talk", "unspecified"),
    ("早上好，今天天气真不错。", None, None, None, "small_talk", "unspecified"),
    ("嗨，你在吗？", None, None, None, "small_talk", "unspecified"),
    ("下午好呀，吃午饭了吗？", None, None, None, "small_talk", "unspecified"),
    ("哈喽，好久没来找你聊天了。", None, None, None, "small_talk", "unspecified"),
    ("晚上好哇，过来打个卡。", None, None, None, "small_talk", "unspecified"),
    ("嘿，最近过得怎么样？", None, None, None, "small_talk", "unspecified"),
    ("早安呀，新的一周开始了。", None, None, None, "small_talk", "unspecified"),
    ("哈喽，熟悉的感觉又回来啦。", None, None, None, "small_talk", "unspecified"),
    ("嗨，顺路打声招呼。", None, None, None, "small_talk", "unspecified"),
    # --- Pure other ---
    ("测试一下网络连接。", None, None, None, "other", "unspecified"),
    ("发错地方了，不好意思。", None, None, None, "other", "unspecified"),
    ("123456 试音。", None, None, None, "other", "unspecified"),
    ("备忘：周四下午三点去拿快递。", None, None, None, "other", "unspecified"),
    ("这条只是占位用的。", None, None, None, "other", "unspecified"),
    ("刚才粘贴错内容了。", None, None, None, "other", "unspecified"),
    ("我在检查字体和换行显示。", None, None, None, "other", "unspecified"),
    ("先存个书名：《非暴力沟通》。", None, None, None, "other", "unspecified"),
    ("记一下今天的日程编号 A-09。", None, None, None, "other", "unspecified"),
    ("误点了回车发出来的。", None, None, None, "other", "unspecified"),
    ("这是复制来的剪贴板草稿。", None, None, None, "other", "unspecified"),
    ("语音识别测试：今天是星期五。", None, None, None, "other", "unspecified"),
    ("留个空白标记，稍后整理。", None, None, None, "other", "unspecified"),
    ("我把会议链接贴错窗口了。", None, None, None, "other", "unspecified"),
]


# ---------------------------------------------------------------------------
# Completely DISJOINT pool for the 180-sample balanced external stress test
# (30 samples per intent class, zero overlap with TRAIN_STEMS, INTENT_CLAUSES,
# dev, or holdout).
# ---------------------------------------------------------------------------
EXT_TEST_STEMS: list[tuple[str, float | None, float | None, float | None]] = [
    ("连着三天帮部门赶标书，眼睛酸得发花，活多得压得我直不起腰", 0.75, None, None),
    ("期中考试和社团汇演撞在同一周，每天时间根本不够用", 0.65, None, None),
    ("店里高峰期人手不够，我一个人顶三个岗，累到快虚脱", 0.80, None, None),
    ("刚换新岗位要同时消化十几个文档，工作负荷明显超标了", 0.60, None, None),
    ("马上要查执业资格证成绩，我这会儿紧张得连饭都吃不下", None, 0.70, None),
    ("第一次独立开车上高速，握着方向盘一直心里打鼓", None, 0.65, None),
    ("牙痛拖了半个月明天终于要拔智齿，一想起来就心里发毛", None, 0.60, None),
    ("项目演示还有半小时开场，我总担心演示环境临时出故障", None, 0.65, None),
    ("养了四年的小猫走丢还没找回来，我整个人一点精神都没有", None, None, 0.75),
    ("老同学聚会只有我没收到邀请，知道以后心里凉了半截", None, None, 0.60),
    ("辛辛苦苦画了一周的插画没人看，现在提笔的兴致都没了", None, None, 0.55),
    ("连续雨天加上独自过节，这几天情绪低沉得什么都不想干", None, None, 0.65),
    ("既要通宵改答辩材料，又怕评委问倒我，压得喘不过气还发慌", 0.75, 0.70, None),
    ("加班一整月绩效却拿了丙等，身体被掏空心里也彻底灰了", 0.70, None, 0.70),
    ("被通知部门重组后又失落又惶恐，总怕下一秒就被边缘化", None, 0.65, 0.60),
    ("我表弟备战高考紧张到拉肚子，我作为旁观者只能安慰他，我自己挺稳", None, None, None),
    ("前两年做创业项目时天天焦虑透支，退出之后现在日子清净极了", None, None, None),
    ("剧本杀里我的角色台词是‘我已经被绝望压垮’，今天和朋友玩得超开心", None, None, None),
    ("体检报告显示血压和心率全在理想区间，我不是担心，只是挺欣慰", None, None, None),
    ("刚把阳台的番茄苗移栽进大盆里，泥土味闻着真让人舒坦", None, None, None),
]

EXT_TEST_INTENTS: dict[tuple[str, str], list[str]] = {
    ("venting", "unspecified"): [
        "纯属找个地方倒倒心里的苦水。",
        "讲出来能透气些，憋着太闷了。",
        "就想随便叙叨叙叨这桩事。",
    ],
    ("venting", "declined"): [
        "千万别给我开处方或者提方法，安静听完就好。",
        "先停住别支招，我现在听不进任何建议。",
        "不用帮我筹划对策，让我说完这口气就够了。",
    ],
    ("seeking_practical_help", "requested"): [
        "能给两个当下就能照着做的具体办法吗？",
        "遇到这种状况，你推荐我先采取哪一步行动？",
        "教教我怎么实际处理眼前这摊事吧。",
        "有没有好上手的实操方案可以马上用起来？",
        "请直接给点可落地的解决思路。",
        "帮我挑一个最省力的应对小措施呗。",
    ],
    ("seeking_clarification", "unspecified"): [
        "陪我掰扯清楚，我到底卡在哪个环节了？",
        "我脑子像浆糊一样，帮我把真正诱因找出来好吗？",
        "能一起理清这几层混杂的念头吗？",
        "我想弄明白自己是怕吃亏还是怕丢面子，帮我拆拆看？",
        "帮我厘清眼前最核心的那个结在哪里。",
        "陪我分辨一下情绪和事实各占哪一块吧。",
    ],
    ("ending", "unspecified"): [
        "先打住吧，我要起身去煮面吃了，回聊。",
        "时间差不多了，今天对话先收尾，晚安啦。",
        "我要进地铁没信号了，这次先告辞。",
        "好了就讲到这，我去处理家务了，再会。",
        "先退出来歇一会儿，下回再继续聊。",
        "聊完啦，我得关机去睡觉，拜拜。",
    ],
    ("small_talk", "unspecified"): [
        "哈喽，今天外面风挺舒服的，先来问个好。",
        "早安呀，刚泡好茶过来打声招呼。",
        "嗨呀，路过窗口冒个头，晚上好。",
        "你好哇，忙里偷闲来跟你打个照面。",
        "午安，顺手过来寒暄一声。",
        "嘿，许久未上线，先道声你好。",
    ],
    ("other", "unspecified"): [
        "这条是复制错窗口的草稿片段。",
        "我顺手拿这里当临时剪贴板存一行字。",
        "正在调试键盘输入法，这条不是提问。",
        "这是书摘本里抄录的一行素材。",
        "发错人了，原本打算传给自己手机的。",
        "留个记号：待会儿核对这份文本。",
    ],
}


def normalize_clause(text: str) -> str:
    return re.sub(r"[\s，。！？；：、,.!?;:'\"‘’“”（）()【】\[\]]+", "", text).strip()


def extract_clauses(text: str) -> set[str]:
    parts = re.split(r"[。！？!?；;\n]+", text)
    result = set()
    for p in parts:
        norm = normalize_clause(p)
        if len(norm) >= 4:
            result.add(norm)
    return result


def load_adjudicated_splits(
    fixture_path: Path, adjudicated_csv: Path
) -> tuple[list[dict], list[dict]]:
    cases = json.loads(fixture_path.read_text("utf-8"))
    meta = {c["id"]: c for c in cases}
    with adjudicated_csv.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    dev_rows, holdout_rows = [], []
    for r in rows:
        m = meta[r["id"]]
        item = {
            "id": r["id"],
            "family": m["family"],
            "split": m["split"],
            "source": "adjudicated_" + m["split"],
            "text": r["text"],
            "stress": None if r["stress"].strip() == "null" else float(r["stress"]),
            "anxiety": None if r["anxiety"].strip() == "null" else float(r["anxiety"]),
            "low_mood": None if r["low_mood"].strip() == "null" else float(r["low_mood"]),
            "intent": r["intent"],
            "advice_preference": r["advice_preference"],
        }
        if m["split"] == "dev":
            dev_rows.append(item)
        else:
            holdout_rows.append(item)
    return dev_rows, holdout_rows


def build_synthetic_train(seed: int = 20261127) -> list[dict]:
    rng = random.Random(seed)
    samples: list[dict] = []
    idx = 0

    # 1. All stems paired with balanced sample of intent clauses across all 7 buckets.
    buckets = list(INTENT_CLAUSES.keys())
    connectors = ["。", "。", "。", "，", "；", " "]
    for s_idx, (stem, stress, anxiety, low_mood, cat) in enumerate(TRAIN_STEMS):
        for intent, pref in buckets:
            phrases = INTENT_CLAUSES[(intent, pref)]
            # Sample 4 diverse intent clauses per stem-bucket so class balance stays clean
            chosen = rng.sample(phrases, k=4)
            for p_idx, phrase in enumerate(chosen):
                idx += 1
                conn = rng.choice(connectors)
                # 15% reversed order (intent first, then context) for naturalness
                if p_idx == 3 and intent in (
                    "seeking_practical_help",
                    "seeking_clarification",
                    "venting",
                    "ending",
                    "small_talk",
                ):
                    p_clean = phrase.rstrip("。！？!?")
                    text = f"{p_clean}，{stem}。"
                else:
                    stem_clean = stem.rstrip("。！？!?")
                    text = f"{stem_clean}{conn}{phrase}"
                # Slight intensity jitter (+-0.05) on synthetic stems for calibration smoothness
                def jitter(v: float | None) -> float | None:
                    if v is None or v == 0.0:
                        return v
                    return round(min(0.95, max(0.15, v + rng.choice((-0.05, 0.0, 0.05)))), 2)

                samples.append(
                    {
                        "id": f"SYN_{idx:05d}",
                        "family": f"SYN_S{s_idx:03d}",
                        "split": "train_aug",
                        "source": f"synthetic_{cat}",
                        "text": text,
                        "stress": jitter(stress),
                        "anxiety": jitter(anxiety),
                        "low_mood": jitter(low_mood),
                        "intent": intent,
                        "advice_preference": pref,
                    }
                )

    # 2. Standalone single-turn utterances (repeated with mild surface variation)
    end_puncts = ["", "。", "！", "…"]
    for u_idx, (text, stress, anxiety, low_mood, intent, pref) in enumerate(STANDALONE_TRAIN):
        idx += 1
        samples.append(
            {
                "id": f"SYN_{idx:05d}",
                "family": f"SYN_U{u_idx:03d}",
                "split": "train_aug",
                "source": "synthetic_standalone",
                "text": text,
                "stress": stress,
                "anxiety": anxiety,
                "low_mood": low_mood,
                "intent": intent,
                "advice_preference": pref,
            }
        )
        # Add 1 slight punctuation/colloquial variant for standalone short utterances
        if intent in ("ending", "small_talk", "other"):
            idx += 1
            base = text.rstrip("。！？!?")
            alt = base + rng.choice(end_puncts)
            if alt != text:
                samples.append(
                    {
                        "id": f"SYN_{idx:05d}",
                        "family": f"SYN_U{u_idx:03d}",
                        "split": "train_aug",
                        "source": "synthetic_standalone_var",
                        "text": alt,
                        "stress": stress,
                        "anxiety": anxiety,
                        "low_mood": low_mood,
                        "intent": intent,
                        "advice_preference": pref,
                    }
                )

    # 3. Extra standalone pure-emotion venting (no suffix at all!) from emotional stems
    for s_idx, (stem, stress, anxiety, low_mood, cat) in enumerate(TRAIN_STEMS):
        if any(v is not None and v > 0 for v in (stress, anxiety, low_mood)):
            idx += 1
            samples.append(
                {
                    "id": f"SYN_{idx:05d}",
                    "family": f"SYN_S{s_idx:03d}",
                    "split": "train_aug",
                    "source": "synthetic_implicit_venting",
                    "text": stem + "。",
                    "stress": stress,
                    "anxiety": anxiety,
                    "low_mood": low_mood,
                    "intent": "venting",
                    "advice_preference": "unspecified",
                }
            )

    rng.shuffle(samples)
    return samples


def build_balanced_ext_test(seed: int = 20261128) -> list[dict]:
    """Build 180-sample balanced external generalization test (30 per intent class)."""
    rng = random.Random(seed)
    rows: list[dict] = []
    idx = 0

    # For each of the 6 intent classes, generate exactly 30 items:
    # - 24 stem + intent combinations
    # - 6 standalone items (for venting: 3 unspecified + 3 declined)
    standalone_ext = {
        "venting": [
            ("连轴转了四天项目终于交差，可整个人已经累散架了。", 0.70, None, None, "unspecified"),
            ("想到明天的英语口试我就坐立不安，手心直发潮。", None, 0.65, None, "unspecified"),
            ("精心准备的惊喜被泼了冷水，心里闷得发酸。", None, None, 0.60, "unspecified"),
            ("今天特别糟心，别给我提方案，静静听我说完就行。", None, None, 0.55, "declined"),
            ("加班压得我透不过气，先别分析怎么改进，我就想发泄一下。", 0.75, None, None, "declined"),
            ("心里慌得很，不需要你支招，陪我待一会儿讲讲就行。", None, 0.65, None, "declined"),
        ],
        "seeking_practical_help": [
            ("最近一临近演讲就手抖心慌，有什么立刻能用的镇定小方法吗？", None, 0.65, None, "requested"),
            ("手头五个紧急任务全挤在一块，能帮我定一个先做哪件的实操顺序吗？", 0.75, None, None, "requested"),
            ("这周提不起一点干劲，给我推荐一个五分钟就能启动的小行动吧。", None, None, 0.60, "requested"),
            ("怎么跟反复加需求的甲方沟通拒绝？能给两句具体参考话术吗？", 0.55, None, None, "requested"),
            ("晚上脑子停不下来导致失眠，有没有今晚就能照做的助眠步骤？", None, 0.60, None, "requested"),
            ("被拒稿后情绪很低沉，能告诉我接下来最实际的两步怎么调整吗？", None, None, 0.65, "requested"),
        ],
        "seeking_clarification": [
            ("我分不清自己是在逃避工作还是真的精力耗尽了，能陪我捋捋吗？", 0.55, None, None, "unspecified"),
            ("为什么一到聚会我就莫名紧绷？想请你帮我分析下背后的点。", None, 0.55, None, "unspecified"),
            ("面对两个都不算完美的offer，帮我理清自己最看重的到底是什么。", None, None, None, "unspecified"),
            ("我既想开口拒绝又怕得罪人，能不能帮我把这层纠结拆开看看？", None, 0.50, None, "unspecified"),
            ("最近莫名提不起精神，能通过几个问题帮我找找原因吗？", None, None, 0.55, "unspecified"),
            ("感觉愧疚和委屈混在一起，帮我把这两部分感受区分清楚行吗？", None, None, 0.50, "unspecified"),
        ],
        "ending": [
            ("时间不早啦，先收工去休息了，下回聊。", None, None, None, "unspecified"),
            ("快递员敲门了，我先离线啦，拜拜。", None, None, None, "unspecified"),
            ("好了今天就先停在这儿，祝晚安。", None, None, None, "unspecified"),
            ("要进会议室了，这次对话先告一段落。", None, None, None, "unspecified"),
            ("先不说了，我要出门遛狗去啦，再会。", None, None, None, "unspecified"),
            ("聊完心里的事轻松多了，先撤退啦，谢谢。", None, None, None, "unspecified"),
        ],
        "small_talk": [
            ("早上好呀，刚拉开窗帘晒太阳，顺便跟你问声好。", None, None, None, "unspecified"),
            ("嗨喽，午饭吃得怎么样呀？", None, None, None, "unspecified"),
            ("晚上好，路过打个招呼。", None, None, None, "unspecified"),
            ("哈喽哈喽，隔了好几天又来串门啦。", None, None, None, "unspecified"),
            ("嘿，周末好呀，今天过得顺心吗？", None, None, None, "unspecified"),
            ("午安，泡了杯咖啡顺便来跟你打个照面。", None, None, None, "unspecified"),
        ],
        "other": [
            ("这条是我误触粘贴的临时备忘。", None, None, None, "unspecified"),
            ("试一下麦和断句功能是否正常。", None, None, None, "unspecified"),
            ("发错对话框了，请忽略这条记录。", None, None, None, "unspecified"),
            ("备忘录：明早八点半带身份证去政务大厅。", None, None, None, "unspecified"),
            ("这是从杂志里摘抄的一行排版样例。", None, None, None, "unspecified"),
            ("空白占位编号 T-01。", None, None, None, "unspecified"),
        ],
    }

    for intent in INTENTS:
        # 24 spliced items
        if intent == "venting":
            pool = [
                ("unspecified", p) for p in EXT_TEST_INTENTS[("venting", "unspecified")]
            ] + [
                ("declined", p) for p in EXT_TEST_INTENTS[("venting", "declined")]
            ]
        else:
            pref = "requested" if intent == "seeking_practical_help" else "unspecified"
            pool = [(pref, p) for p in EXT_TEST_INTENTS[(intent, pref)]]

        stems_order = list(EXT_TEST_STEMS)
        rng.shuffle(stems_order)
        # Need 24 items from 20 stems -> wrap around 4 stems with different phrases
        for k in range(24):
            stem, s, a, lm = stems_order[k % len(stems_order)]
            pref, phrase = pool[k % len(pool)]
            idx += 1
            rows.append(
                {
                    "id": f"EXT_{idx:03d}",
                    "family": f"EXT_S{k % len(stems_order):02d}",
                    "split": "balanced_ext_test",
                    "source": "external_balanced_spliced",
                    "text": f"{stem}。{phrase}",
                    "stress": s,
                    "anxiety": a,
                    "low_mood": lm,
                    "intent": intent,
                    "advice_preference": pref,
                }
            )
        for u_text, s, a, lm, pref in standalone_ext[intent]:
            idx += 1
            rows.append(
                {
                    "id": f"EXT_{idx:03d}",
                    "family": f"EXT_U{idx:03d}",
                    "split": "balanced_ext_test",
                    "source": "external_balanced_standalone",
                    "text": u_text,
                    "stress": s,
                    "anxiety": a,
                    "low_mood": lm,
                    "intent": intent,
                    "advice_preference": pref,
                }
            )

    return rows


def verify_no_leakage(
    train_aug: list[dict], ext_test: list[dict], dev_rows: list[dict], holdout_rows: list[dict]
) -> dict:
    holdout_texts = {normalize_clause(r["text"]) for r in holdout_rows}
    holdout_clauses = set()
    for r in holdout_rows:
        holdout_clauses |= extract_clauses(r["text"])

    dev_clauses = set()
    for r in dev_rows:
        dev_clauses |= extract_clauses(r["text"])

    aug_texts = {normalize_clause(r["text"]) for r in train_aug}
    aug_clauses = set()
    for r in train_aug:
        aug_clauses |= extract_clauses(r["text"])

    ext_clauses = set()
    for r in ext_test:
        ext_clauses |= extract_clauses(r["text"])

    exact_aug_ho = aug_texts & holdout_texts
    clause_aug_ho = aug_clauses & holdout_clauses
    clause_ext_ho = ext_clauses & holdout_clauses
    clause_ext_aug = ext_clauses & aug_clauses
    clause_ext_dev = ext_clauses & dev_clauses

    report = {
        "exact_train_aug_vs_holdout": len(exact_aug_ho),
        "clause_train_aug_vs_holdout": len(clause_aug_ho),
        "clause_ext_test_vs_holdout": len(clause_ext_ho),
        "clause_ext_test_vs_train_aug": len(clause_ext_aug),
        "clause_ext_test_vs_dev": len(clause_ext_dev),
        "leakage_examples": {
            "aug_vs_holdout": sorted(clause_aug_ho)[:10],
            "ext_vs_holdout": sorted(clause_ext_ho)[:10],
            "ext_vs_aug": sorted(clause_ext_aug)[:10],
            "ext_vs_dev": sorted(clause_ext_dev)[:10],
        },
    }
    if exact_aug_ho or clause_aug_ho or clause_ext_ho or clause_ext_aug or clause_ext_dev:
        raise AssertionError(f"Leakage detected! {json.dumps(report, ensure_ascii=False, indent=2)}")
    return report


def write_jsonl(path: Path, rows: list[dict]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"
    path.write_text(content, encoding="utf-8")
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--adjudicated",
        type=Path,
        default=ROOT / "private/reviews/state-intent/裁定.csv",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=ROOT / "work/state_intent_model/data",
    )
    parser.add_argument("--seed", type=int, default=20261127)
    args = parser.parse_args()

    dev_rows, holdout_rows = load_adjudicated_splits(
        ROOT / "tests/fixtures/state_intent_eval.json", args.adjudicated
    )
    train_aug = build_synthetic_train(seed=args.seed)
    ext_test = build_balanced_ext_test(seed=args.seed + 1)

    leakage = verify_no_leakage(train_aug, ext_test, dev_rows, holdout_rows)

    sha_dev = write_jsonl(args.out_dir / "dev_adjudicated.jsonl", dev_rows)
    sha_aug = write_jsonl(args.out_dir / "train_aug.jsonl", train_aug)
    sha_ext = write_jsonl(args.out_dir / "balanced_ext_test.jsonl", ext_test)

    manifest = {
        "seed": args.seed,
        "counts": {
            "dev_adjudicated": len(dev_rows),
            "holdout_adjudicated_frozen": len(holdout_rows),
            "train_aug": len(train_aug),
            "balanced_ext_test": len(ext_test),
        },
        "train_aug_intent_dist": dict(Counter(r["intent"] for r in train_aug)),
        "train_aug_pref_dist": dict(Counter(r["advice_preference"] for r in train_aug)),
        "ext_test_intent_dist": dict(Counter(r["intent"] for r in ext_test)),
        "sha256": {
            "dev_adjudicated.jsonl": sha_dev,
            "train_aug.jsonl": sha_aug,
            "balanced_ext_test.jsonl": sha_ext,
        },
        "anti_leakage_audit": leakage,
    }
    (args.out_dir / "dataset_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
