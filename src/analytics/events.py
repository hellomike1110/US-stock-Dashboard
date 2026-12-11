"""Offline catalyst calendar: company / regulatory / macro events that matter to TSLA.

Static by design (deterministic, no network). Includes beginner-friendly educational
background, significance, stock-price transmission logic, and multi-scenario playbooks.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

_TZ_ET = ZoneInfo("America/New_York")

EVENTS: list[dict] = [
    {
        "date": "2026-12-03",
        "symbol": "TSLA",
        "importance": 3,
        "title": "特斯拉年度股东大会（美东 16:00，收盘后）",
        "note": "三项例行议案；无合并投票。风险点在马斯克 Q&A 是否谈及产品/战略时间表。",
        "background": (
            "上市公司每年召开一次股东大会（Annual Shareholder Meeting），由全体股东对董事会改选、"
            "高管薪酬方案及公司重大议案进行投票。特斯拉的股东大会因为马斯克（Elon Musk）通常会亲自发表演讲并回答投资人提问，"
            "经常顺带透露 Robotaxi、FSD、Optimus 人形机器人等未来业务进展。"
        ),
        "why_it_matters": (
            "对特斯拉这类高成长科技股而言，市场给它的高估值很大一部分来自对未来 3~5 年新业务的预期。"
            "即使正式投票议案本身偏例行，管理层在现场释放的新时间表或表态也会直接重塑市场预期。"
        ),
        "price_impact_logic": (
            "• 偏利好传导：若马斯克给出更清晰的 FSD/Robotaxi 商业化时间节点，或缓解市场对治理/精力分散的担忧，"
            "会强化成长叙事，吸引资金提升估值倍数（PE），推动盘后或次日高开。\n"
            "• 偏利空传导：若关键议案遭遇意外反对、核心产品进度表推迟，或释放令市场担忧的资本运作信号，"
            "高估值科技股容易出现预期落空引发的快速回调。"
        ),
        "watch_checklist": [
            "高管 Q&A 中关于 FSD、Robotaxi 与新车型量产时间是否提前或推迟",
            "股东投票结果是否平稳通过，有无引发公司治理争议",
        ],
        "scenarios": [
            {
                "label": "乐观剧本：释放超预期路线图",
                "tone": "bull",
                "business_impact": "Robotaxi 商业化或新车型量产时间表提前，巩固特斯拉在 AI 与自动驾驶赛道的领先预期。",
                "stock_impact": "盘后或次日易出现放量高开，成长估值重获提振，短线有望冲击上方压力位。",
            },
            {
                "label": "中性剧本：例行议案平稳通过，无新爆点",
                "tone": "neutral",
                "business_impact": "公司治理维持现状，核心业务节奏与此前指引一致，基本面无明显增量变化。",
                "stock_impact": "股价短线波动收敛，市场迅速回归原有技术面趋势与后续更重磅事件（如 FSD 审批、交付量）。",
            },
            {
                "label": "悲观剧本：时间表推迟或治理争议升温",
                "tone": "bear",
                "business_impact": "若关键新产品再度跳票，或引发管理层精力分散/股权稀释担忧，机构会下调中长期溢价。",
                "stock_impact": "高估值情绪降温，短线易触发获利盘回吐，向下回踩短期均线或关键支撑位。",
            },
        ],
    },
    {
        "date": "2026-12-15",
        "symbol": "TSLA",
        "importance": 5,
        "title": "欧盟 FSD 全欧审批投票",
        "note": "否决将推翻已在 12 国取得的国家级批准，属真正二元事件。",
        "background": (
            "FSD（Full Self-Driving，完全自动驾驶）是特斯拉从「传统汽车制造商」向「AI 与软件服务商」转型的核心引擎。"
            "欧洲是全球第二大高端电动车市场，欧盟层面的统一监管审批决定了特斯拉能否在全欧大规模推送 FSD 订阅服务。"
        ),
        "why_it_matters": (
            "卖车是一次性收入且毛利率受价格战挤压，而 FSD 软件订阅属于高毛利、可持续的经常性收入。"
            "华尔街给特斯拉高于传统车企数倍的估值，很大程度上押注于 FSD 在全球的落地与变现能力。"
            "此类审批属于「二元事件」（Binary Event：要么通过、要么否决），结果公布瞬间会带来剧烈定价重估。"
        ),
        "price_impact_logic": (
            "• 通过（重大利好）：打开欧洲高毛利软件订阅增量市场，验证 FSD 安全性已获严苛监管认可，"
            "市场会上调未来软件收入与盈利预期，股价往往直接跳空高开。\n"
            "• 否决或大幅延期（重大利空）：不仅欧洲商业化受阻，还会推翻此前的局部审批进展，"
            "打击市场对「自动驾驶全球落地速度」的信心，极易引发跳空低开（此时原有的技术支撑位可能直接失效）。"
        ),
        "watch_checklist": [
            "正式表决结果：无条件通过、附带限制条件通过，还是被否决/延期",
            "事件前 1~2 天警惕波动率放大，避免在结果未明前重仓押注单边方向",
        ],
        "scenarios": [
            {
                "label": "剧本 A（利好）：欧盟正式投票通过",
                "tone": "bull",
                "business_impact": "特斯拉获得在欧盟 27 国统一推送 FSD 的通行证，直接打开高毛利软件订阅收入增量，并大幅增强全球其他监管机构（如亚太地区）的示范效应。",
                "stock_impact": "属于重大超预期/靴子落地利好，股价大概率盘前或盘中大幅跳空高开，并可能触发空头回补与估值体系向 AI 软件倾斜。",
            },
            {
                "label": "剧本 B（中性偏震荡）：附带严格限制通过或延期表决",
                "tone": "neutral",
                "business_impact": "FSD 仍保留欧洲落地希望，但功能受限（例如仍需高频接管）或商业化时间被推迟数月，短期难以贡献显著软件收入。",
                "stock_impact": "市场先失望回落、随后消化利空，股价往往呈现先急跌后宽幅震荡走势，等待下一次听证会或修订方案。",
            },
            {
                "label": "剧本 C（重大利空）：投票遭到否决",
                "tone": "bear",
                "business_impact": "不仅全欧准入失败，还将推翻此前在 12 国取得的国家级试点批准，欧洲 FSD 变现进程被大幅拉长，直接打击自动驾驶全球化叙事。",
                "stock_impact": "极易引发大幅跳空低开（技术支撑位可能瞬间被击穿），高估值溢价快速压缩，短线风险极高，切忌盲目抄底。",
            },
        ],
    },
    {
        "date": "2026-12-15",
        "symbol": "MACRO",
        "importance": 4,
        "title": "美联储 FOMC 议息会议（12 月）",
        "note": "利率决策本身通常已被提前定价，关键看「点阵图」和鲍威尔对 2027 年利率路径的指引。",
        "background": (
            "FOMC（联邦公开市场委员会）是美联储制定美国基准利率的最高决策机构，每年召开 8 次会议。"
            "基准利率相当于全球金融市场的「资金价格」：利率越高，借钱成本越贵、无风险国债收益率越高；利率越低，市场流动性越宽松。"
        ),
        "why_it_matters": (
            "看 FOMC 绝不能只看当次加息/降息多少，更要看它是否「超出市场预期」以及点阵图（Dot Plot，美联储官员对未来利率的预测分布）。"
            "特斯拉属于典型的高估值成长股 + 汽车大宗消费品，对利率极其敏感。"
        ),
        "price_impact_logic": (
            "• 鹰派超预期（利率更高 / 降息推迟 → 利空 TSLA）：① 购车贷款利率居高不下，直接抑制消费者买车需求；"
            "② 美债收益率上升，数学上会压低科技股未来现金流的折现现值（杀估值）。\n"
            "• 鸽派超预期（释放宽松/降息信号 → 利好 TSLA）：融资与车贷成本下降预期升温，风险偏好回升，"
            "成长股与纳斯达克整体通常迎来估值修复行情。"
        ),
        "watch_checklist": [
            "利率决议是否与市场主流预期一致",
            "点阵图显示的 2027 年利率中值变化，以及新闻发布会措辞偏「鹰派」还是「鸽派」",
        ],
        "scenarios": [
            {
                "label": "鸽派剧本：利率符合预期 + 2027 释放宽松信号",
                "tone": "bull",
                "business_impact": "市场预期车贷利率与企业融资成本见顶回落，有助于改善消费者购车负担能力，缓解汽车需求压力。",
                "stock_impact": "美债收益率回落，纳斯达克与高弹性成长股普遍大涨，TSLA 往往作为高 Beta 标的领涨修复。",
            },
            {
                "label": "中性剧本：利率与点阵图完全符合市场一致预期",
                "tone": "neutral",
                "business_impact": "宏观利率环境没有新变化，企业经营与终端车贷利率维持既有水平。",
                "stock_impact": "决议公布瞬间常有上下插针波动（洗盘），但收盘前后大概率回归原有趋势，由公司自身消息主导。",
            },
            {
                "label": "鹰派剧本：暗示更高更久利率（Higher for Longer）",
                "tone": "bear",
                "business_impact": "高车贷利率继续压制终端销量，公司可能被迫维持低息金融补贴，进一步侵蚀汽车毛利率。",
                "stock_impact": "10 年期美债收益率飙升直接「杀估值」，高市盈率科技股普跌，TSLA 容易遭遇系统性抛压。",
            },
        ],
    },
    {
        "date": "2026-12-31",
        "symbol": "MACRO",
        "importance": 2,
        "title": "年末最后交易日（税务与机构再平衡窗口）",
        "note": "机构调仓与税务收割叠加假期，市场流动性偏薄，容易出现无基本面支撑的异动。",
        "background": (
            "美股个人和机构投资者在自然年结束前，常进行「税务亏损收割」（Tax-Loss Harvesting，卖出浮亏股票抵税）"
            "以及基金年末「仓位再平衡」（把涨太多的股票减一点、买回低配资产，使投资组合回到目标比例）。"
        ),
        "why_it_matters": (
            "年末圣诞至元旦期间，大量华尔街交易员休假，市场成交量通常明显低于平日。"
            "在流动性偏薄的环境下，哪怕是一笔中等规模的机构再平衡卖单或买单，都可能造成价格短线剧烈波动。"
        ),
        "price_impact_logic": (
            "• 短期扰动为主：若全年涨幅较大，可能遭遇机构被动减仓再平衡；若全年跌幅较大，可能遭遇税务抛压。"
            "但这类资金流动属于「日历效应」而非基本面恶化，往往在次年 1 月初迅速回流修复。\n"
            "• 交易启示：此窗口内的突破或跌破若缺乏成交量配合，假信号概率偏高，不宜过度解读。"
        ),
        "watch_checklist": [
            "观察成交量（RVOL）是否明显低于 20 日均量，防范薄流动性下的假突破",
            "避免把年末被动调仓误判为公司基本面拐点",
        ],
        "scenarios": [
            {
                "label": "剧本 A：粉饰橱窗效应（Window Dressing）小幅走强",
                "tone": "bull",
                "business_impact": "对特斯拉实际经营无任何影响，纯属部分基金年末买入当年明星股以美化持仓报告。",
                "stock_impact": "缩量温和收红，但持续性需看次年 1 月首个交易周真实资金回归后的表现。",
            },
            {
                "label": "剧本 B：缩量窄幅横盘",
                "tone": "neutral",
                "business_impact": "基本面平静，市场普遍观望即将到来的 Q4 交付数据。",
                "stock_impact": "全天波动小、成交量明显低于 20 日均量，最适合耐心等待，不宜频繁操作。",
            },
            {
                "label": "剧本 C：年末被动再平衡抛压",
                "tone": "bear",
                "business_impact": "并非基本面恶化，而是大型基金按规则卖出超配仓位锁定年度收益。",
                "stock_impact": "尾盘可能出现莫名其妙的急跌，但若无利空新闻配合，通常属于短期噪声，次年开盘易修复。",
            },
        ],
    },
    {
        "date": "2027-01-02",
        "symbol": "TSLA",
        "importance": 4,
        "title": "特斯拉 Q4 全球产销量 / 交付数据公布（预计 1 月初）",
        "note": "历史上是特斯拉年度最重要的基本面高频验证节点之一。",
        "background": (
            "特斯拉每个季度结束后的第 2 天左右（在正式财报之前约 3 周），会率先公布上一季度的全球汽车「生产量（Production）」"
            "和「交付量（Deliveries）」，以及储能装机量（GWh）。这是验证公司终端需求最直接的硬数据。"
        ),
        "why_it_matters": (
            "交付量直接决定了汽车业务营收的大盘子，也能提前反映出公司在降价促销、车型换代或竞争加剧背景下的真实卖车能力。"
            "因为公布时间远早于财报，它是市场给整个季度业绩「提前打分」的风向标。"
        ),
        "price_impact_logic": (
            "• 高于华尔街一致预期（利好）：证明终端需求强劲，市场会立刻上调即将公布的 Q4 营收与利润预测，推动股价走强。\n"
            "• 低于预期或产量远高于交付量（利空）：说明卖车速度慢于造车速度、库存积压上升，市场会担心后续不得不再次降价促销，"
            "进而压低毛利率，股价常在数据公布当日大幅承压。"
        ),
        "watch_checklist": [
            "实际交付量 vs 华尔街一致预期（Consensus）的差值",
            "产量与交付量的差额（库存变化）以及储能业务部署量（GWh）增速",
        ],
        "scenarios": [
            {
                "label": "超预期剧本：交付量高于华尔街一致预期 + 储能创新高",
                "tone": "bull",
                "business_impact": "验证终端需求强劲且第二增长曲线（储能）爆发，Q4 营收与规模效应有望双双超预期。",
                "stock_impact": "数据公布当日（常为美股盘前）大概率放量高开高走，为月底财报行情提前预热。",
            },
            {
                "label": "符合预期剧本：交付量贴近预期，产销基本平衡",
                "tone": "neutral",
                "business_impact": "销量中规中矩，但无法单靠销量判断「是不是靠大降价换来的」，利润率悬念留待财报揭晓。",
                "stock_impact": "股价多空分歧，盘中容易冲高回落或宽幅震荡，等待正式财报确认毛利率。",
            },
            {
                "label": "不及预期剧本：交付量明显低于预期且库存积压",
                "tone": "bear",
                "business_impact": "反映需求疲软或竞争冲击加剧，产量大于交付意味着库存上升，后续可能被迫继续降价清库。",
                "stock_impact": "市场提前交易「Q4 营收与毛利双杀」，股价易出现放量下跌，回踩下方重要支撑区。",
            },
        ],
    },
    {
        "date": "2027-01-27",
        "symbol": "TSLA",
        "importance": 5,
        "title": "特斯拉 Q4 及全年财报发布（预计盘后）",
        "note": "核心看汽车毛利率（不含碳积分）、能源业务增速、AI 资本开支与 2027 全年指引。",
        "background": (
            "季度财报（10-Q/10-K 与业绩电话会）是上市公司最全面的「季度体检报告」，披露营收、净利润、毛利率、"
            "自由现金流等核心财务数据，并在盘后电话会中由管理层回答分析师关于未来一年的战略指引。"
        ),
        "why_it_matters": (
            "财报不仅回答「过去三个月赚了多少钱」，更重要的是回答「赚钱效率（毛利率）是在改善还是恶化」以及「明年怎么增长」。"
            "财报夜通常是特斯拉全年单日波动最大的时刻，涨跌幅经常达到 5%~12%。"
        ),
        "price_impact_logic": (
            "• 盈利与毛利率超预期 + 乐观 2027 指引（强利好）：「业绩（EPS）+ 估值（PE）」双击，易触发趋势性大涨。\n"
            "• 毛利率承压或 AI 资本开支（CapEx）激增吞噬现金流（利空）：即使交付量达标，若利润率不及预期或指引保守，"
            "机构会下调全年盈利预测，导致盘后大幅跳空下跌。"
        ),
        "watch_checklist": [
            "汽车业务毛利率（剔除监管碳积分）是否企稳回升",
            "能源发电与储能业务毛利率及营收占比是否持续扩大",
            "自由现金流（FCF）与 AI 算力/工厂资本开支（CapEx）的平衡情况",
        ],
        "scenarios": [
            {
                "label": "戴维斯双击剧本：毛利率回升 + 能源高增 + 乐观 2027 指引",
                "tone": "bull",
                "business_impact": "证明特斯拉在降本增效后恢复了盈利弹性，同时能源与 AI 业务打开新的利润空间，基本面全面向好。",
                "stock_impact": "盘后与次日极易出现 8%~15% 级别的放量跳空大涨，往往开启新一轮中期上升波段。",
            },
            {
                "label": "喜忧参半剧本：业绩达标但指引偏保守 / CapEx 偏高",
                "tone": "neutral",
                "business_impact": "短期财务稳健，但高额 AI 算力投入在短期内压制自由现金流，市场需要时间重新平衡短期利润与长期投入。",
                "stock_impact": "盘后剧烈双向波动（常见「先跌后涨」或「先涨后跌」），次日需看收盘价能否站稳关键均线。",
            },
            {
                "label": "业绩杀剧本：汽车毛利率继续下滑 + 2027 销量指引下调",
                "tone": "bear",
                "business_impact": "意味着价格战仍在吞噬核心造车利润，且新业务尚未能填补盈利缺口，华尔街将集中下调目标价。",
                "stock_impact": "盘后大幅跳空低开，短线多头结构被破坏，需耐心等待财报后 2~3 个交易日情绪出清再评估。",
            },
        ],
    },
    {
        "date": "2027-03-17",
        "symbol": "MACRO",
        "importance": 3,
        "title": "美联储 FOMC 议息会议（3 月）",
        "note": "季末会议同步更新经济预测摘要（SEP）与点阵图，影响全年宏观估值锚。",
        "background": (
            "3 月、6 月、9 月、12 月的 FOMC 会议是季度重磅会议，除了公布当期利率决定，还会同步更新美联储对美国 GDP、"
            "通胀（PCE）、失业率和未来利率路径的官方预测。"
        ),
        "why_it_matters": (
            "年初通胀与就业数据往往决定美联储全年的政策基调。美股科技成长股的整体估值中枢（水涨船高还是水落石出）"
            "高度依赖这份季度宏观预测。"
        ),
        "price_impact_logic": (
            "• 若通胀黏性迫使美联储维持高利率甚至释放紧缩信号，高估值科技板块普遍承压；\n"
            "• 若通胀回落且经济保持软着陆，利率下行空间打开，有利于纳斯达克和特斯拉等成长股估值抬升。"
        ),
        "watch_checklist": [
            "最新经济预测中通胀（PCE）与利率路径是否较 12 月上调或下调",
            "10 年期美债收益率在决议公布后的即时反应方向",
        ],
        "scenarios": [
            {
                "label": "温和利好剧本：通胀预测下调，打开年内降息空间",
                "tone": "bull",
                "business_impact": "宏观金融条件转松，利于全球消费与汽车信贷需求回暖。",
                "stock_impact": "科技成长股整体估值扩张，大盘顺风助力 TSLA 向上突破。",
            },
            {
                "label": "中性剧本：维持观望（Data-Dependent）基调",
                "tone": "neutral",
                "business_impact": "利率路径暂无方向性变化，影响有限。",
                "stock_impact": "短暂波动后回归个股自身基本面与技术面走势。",
            },
            {
                "label": "紧缩利空剧本：通胀抬头迫使点阵图上移",
                "tone": "bear",
                "business_impact": "融资与购车成本继续高企，压制可选消费品需求。",
                "stock_impact": "无风险利率走高导致成长股普遍回调，高估值标的跌幅往往大于大盘。",
            },
        ],
    },
]


# ---------------------------------------------------------------------------
# 外部事件源：优先读 data/events.json，便于非程序员维护；任何异常回退内置 EVENTS
# ---------------------------------------------------------------------------
_JSON_PATH = Path(__file__).resolve().parents[2] / "data" / "events.json"

_REQUIRED_KEYS = ("date", "symbol", "importance", "title", "note")


def _load_events() -> list[dict]:
    """读取外部 JSON 事件表；文件缺失、格式错误或字段不全时回退到内置 EVENTS，保证页面不崩。"""
    try:
        with _JSON_PATH.open(encoding="utf-8") as fh:
            payload = json.load(fh)
        raw = payload.get("events") if isinstance(payload, dict) else payload
        if not isinstance(raw, list) or not raw:
            return EVENTS
        events = [
            item
            for item in raw
            if isinstance(item, dict) and all(key in item for key in _REQUIRED_KEYS)
        ]
        return events or EVENTS
    except Exception:
        return EVENTS


_EVENTS: list[dict] = _load_events()


def _is_event_already_passed(event_date: datetime.date, title: str, now_et: datetime) -> bool:
    """Return True if an event has already passed relative to current US Eastern Time."""
    today_et = now_et.date()
    if event_date < today_et:
        return True
    if event_date == today_et:
        # Pre-market events (e.g. 08:30 ET CPI / NFP) are past after 09:00 ET
        if any(tok in title for tok in ("08:30", "盘前")) and now_et.hour >= 9:
            return True
        # Regular/same-day events are past once regular market closes at 16:00 ET
        if now_et.hour >= 16:
            return True
    return False


def upcoming(
    as_of: str,
    days: int = 45,
    symbol: str | None = "TSLA",
    exclude_past_realtime: bool = True,
) -> list[dict]:
    """Return strictly upcoming events after closed report date `as_of` (and not yet passed in real ET time)."""
    try:
        base = datetime.strptime(as_of[:10], "%Y-%m-%d").date()
    except ValueError:
        return []

    now_et = datetime.now(_TZ_ET)
    ref_date = max(base, now_et.date()) if exclude_past_realtime else base

    out = []
    for e in _load_events():
        try:
            d = datetime.strptime(e["date"], "%Y-%m-%d").date()
        except ValueError:
            continue
        # Strictly future relative to closed trading date `base` (delta >= 1)
        if d <= base:
            continue
        if exclude_past_realtime and _is_event_already_passed(d, e.get("title", ""), now_et):
            continue
        delta = (d - ref_date).days
        if delta < 0 or delta > days:
            continue
        if symbol is None or e["symbol"] in (symbol, "MACRO"):
            item = dict(e)
            item["days_until"] = delta
            out.append(item)
    out.sort(key=lambda x: (x["days_until"], -x["importance"]))
    return out


def next_major(as_of: str, min_importance: int = 4) -> dict | None:
    for e in upcoming(as_of, days=180):
        if e["importance"] >= min_importance:
            return e
    return None
