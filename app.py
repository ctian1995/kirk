from __future__ import annotations

import asyncio
import json
import logging
import os
import random
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import AsyncGenerator, Literal
from logging.handlers import RotatingFileHandler

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from openai import AuthenticationError, OpenAI
from pydantic import BaseModel, Field


app = FastAPI(title="Travel Assistant Agent")
TEMPLATE_PATH = Path(__file__).with_name("templates").joinpath("index.html")
LOG_DIR = Path(__file__).with_name("logs")
LOG_DIR.mkdir(exist_ok=True)

logger = logging.getLogger("travel_assistant")
if not logger.handlers:
    logger.setLevel(logging.INFO)
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    file_handler = RotatingFileHandler(LOG_DIR / "travel_assistant.log", maxBytes=1_000_000, backupCount=3)
    file_handler.setFormatter(formatter)
    logger.addHandler(console_handler)
    logger.addHandler(file_handler)
    logger.propagate = False


Preference = Literal["美食", "博物馆", "自然风光", "历史古迹", "购物", "夜生活"]
Transport = Literal["高铁", "飞机", "自驾", "地铁/公交"]


class TripRequest(BaseModel):
    origin_city: str | None = Field(default="", description="可选出发地")
    destination_city: str = Field(min_length=1, description="目的地")
    depart_date: date
    return_date: date
    preferences: list[Preference] = Field(default_factory=list)
    transport: Transport = "高铁"
    budget_style: Literal["经济", "舒适", "豪华"] = "舒适"


@dataclass
class Spot:
    name: str
    category: str
    image_query: str
    description: str
    est_cost: int


@dataclass
class WeatherNote:
    title: str
    text: str
    recommendation: str


class PlanBlock(BaseModel):
    time: str
    content: str


class AITripDay(BaseModel):
    day: int
    title: str
    summary: str
    blocks: list[PlanBlock]
    spot_names: list[str] = Field(default_factory=list)


class AITripPlan(BaseModel):
    intro: str
    day_plans: list[AITripDay]
    tips: list[str]


CITY_PROFILES: dict[str, dict[str, object]] = {
    "北京": {
        "intro": "适合把古都气质、博物馆和城市漫步一起安排。",
        "spots": [
            Spot("故宫博物院", "历史古迹", "Forbidden City", "中轴线上的核心目的地，适合放在第一天上午。", 120),
            Spot("颐和园", "自然风光", "Summer Palace Beijing", "皇家园林，适合慢节奏半日游。", 50),
            Spot("南锣鼓巷", "美食", "hutong street Beijing", "胡同里边逛边吃，晚间氛围很强。", 0),
            Spot("中国国家博物馆", "博物馆", "National Museum of China", "适合雨天或想要文化密度更高的一天。", 0),
        ],
        "hotel": 520,
        "local": 120,
    },
    "上海": {
        "intro": "现代都市感强，博物馆、江景、夜景都很好排。",
        "spots": [
            Spot("外滩", "历史古迹", "The Bund Shanghai", "黄昏和夜景都很出片。", 0),
            Spot("上海博物馆", "博物馆", "Shanghai Museum", "文博线很稳，适合作为白天主线。", 0),
            Spot("豫园", "历史古迹", "Yuyuan Garden", "传统园林和小吃街结合，适合半日。", 40),
            Spot("武康路", "购物", "Wukang Road Shanghai", "适合城市散步和咖啡店安排。", 0),
        ],
        "hotel": 600,
        "local": 140,
    },
    "成都": {
        "intro": "美食和慢生活很强，适合把吃和城市体验放在一起。",
        "spots": [
            Spot("宽窄巷子", "美食", "Chengdu alley street", "适合第一晚轻松开场。", 0),
            Spot("成都博物馆", "博物馆", "Chengdu Museum", "了解城市历史脉络的好选择。", 0),
            Spot("都江堰", "自然风光", "Dujiangyan", "如果想要一日自然+人文混合，非常适合。", 80),
            Spot("锦里古街", "历史古迹", "Jinli Street Chengdu", "夜游很舒服，适合收尾。", 0),
        ],
        "hotel": 420,
        "local": 100,
    },
    "杭州": {
        "intro": "自然风景和城市审美兼具，适合慢行程。",
        "spots": [
            Spot("西湖", "自然风光", "West Lake Hangzhou", "核心景区，适合留足半天以上。", 0),
            Spot("灵隐寺", "历史古迹", "Lingyin Temple Hangzhou", "人文气息很强，适合清晨。", 45),
            Spot("中国丝绸博物馆", "博物馆", "Silk Museum Hangzhou", "博物馆偏轻松但很有地方特色。", 0),
            Spot("河坊街", "美食", "Hefang Street Hangzhou", "适合晚饭和夜游。", 0),
        ],
        "hotel": 480,
        "local": 110,
    },
    "西安": {
        "intro": "历史密度很高，建议以城墙、博物馆和古迹为主。",
        "spots": [
            Spot("西安城墙", "历史古迹", "Xi'an City Wall", "骑行和散步都适合。", 54),
            Spot("陕西历史博物馆", "博物馆", "Shaanxi History Museum", "文化含金量高，建议提前预约。", 0),
            Spot("回民街", "美食", "Huimin Street Xi'an", "小吃集中，适合晚上安排。", 0),
            Spot("大雁塔", "历史古迹", "Big Wild Goose Pagoda", "可以和周边夜景联动。", 50),
        ],
        "hotel": 380,
        "local": 90,
    },
    "南京": {
        "intro": "适合把民国建筑、城市人文和湖山景色结合起来。",
        "spots": [
            Spot("中山陵", "历史古迹", "Sun Yat-sen Mausoleum Nanjing", "南京最具代表性的地标之一，适合安排在上午。", 0),
            Spot("夫子庙", "美食", "Confucius Temple Nanjing", "吃小吃、逛夜景、感受秦淮河氛围都很合适。", 0),
            Spot("南京博物院", "博物馆", "Nanjing Museum", "适合做一整段文化行程。", 0),
            Spot("玄武湖公园", "自然风光", "Xuanwu Lake Nanjing", "适合傍晚散步和看湖景。", 0),
            Spot("老门东", "历史古迹", "Laomendong Nanjing", "古街区氛围很足，也适合找小吃。", 0),
        ],
        "hotel": 460,
        "local": 95,
    },
}

DEFAULT_SPOTS = {
    "美食": [
        ("城市老街", "food street local", "边逛边吃的首选区域。", 0),
        ("本地夜市", "night market local", "适合晚餐和小吃搜罗。", 0),
    ],
    "博物馆": [
        ("城市博物馆", "city museum", "了解城市历史文化的核心一站。", 0),
        ("艺术馆", "art museum", "适合轻松半天行程。", 30),
    ],
    "自然风光": [
        ("城市公园", "city park", "适合放松和拍照。", 0),
        ("近郊山水", "scenic nature", "适合留一天慢慢逛。", 80),
    ],
    "历史古迹": [
        ("古城墙", "old city wall", "适合步行和拍夜景。", 40),
        ("古街区", "historic street", "很适合放进傍晚时段。", 0),
    ],
    "购物": [
        ("商业街区", "shopping district", "适合傍晚和夜间逛街。", 0),
        ("设计师集合店", "design shopping", "适合半天安排。", 0),
    ],
    "夜生活": [
        ("酒吧街", "bar street", "适合夜间收尾。", 0),
        ("夜景观景点", "night city lights", "拍照氛围很强。", 0),
    ],
}


def get_llm_client() -> OpenAI | None:
    api_key = (os.getenv("DASHSCOPE_API_KEY") or os.getenv("QWEN_API_KEY") or "").strip()
    if not api_key:
        return None
    base_url = os.getenv("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1").strip()
    logger.info("LLM client init | model=%s base_url=%s", get_model_name().strip(), base_url)
    return OpenAI(api_key=api_key, base_url=base_url)


def get_model_name() -> str:
    return os.getenv("QWEN_MODEL", "qwen3-max").strip()


def redact_text(text: str, limit: int = 1200) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[:limit] + "…"


def log_request_summary(req: TripRequest, days: int, candidate_spots: list[Spot], weather_notes: list[dict[str, str]], prompt: str) -> None:
    logger.info(
        "LLM request | destination=%s origin=%s depart=%s return=%s days=%s transport=%s budget=%s prefs=%s candidate_spots=%s weather_days=%s prompt_chars=%s",
        req.destination_city,
        req.origin_city or "未填写",
        req.depart_date.isoformat(),
        req.return_date.isoformat(),
        days,
        req.transport,
        req.budget_style,
        ",".join(req.preferences) if req.preferences else "未指定",
        [spot.name for spot in candidate_spots],
        len(weather_notes),
        len(prompt),
    )
    logger.info("LLM prompt | %s", redact_text(prompt, 4000))


def log_response_summary(raw_text: str, parsed: AITripPlan) -> None:
    logger.info("LLM raw output | %s", redact_text(raw_text, 4000))
    logger.info(
        "LLM parsed | intro=%s day_count=%s tips=%s first_day=%s",
        redact_text(parsed.intro, 200),
        len(parsed.day_plans),
        parsed.tips,
        parsed.day_plans[0].model_dump() if parsed.day_plans else {},
    )


def collect_spots(city: str, prefs: list[str]) -> list[Spot]:
    profile = CITY_PROFILES.get(city)
    pool: list[Spot] = []
    if profile:
        pool.extend(profile["spots"])  # type: ignore[arg-type]
    else:
        for pref in prefs or ["美食", "博物馆", "自然风光"]:
            for name, q, desc, cost in DEFAULT_SPOTS[pref]:
                pool.append(Spot(name, pref, q, desc, cost))

    deduped: list[Spot] = []
    seen: set[str] = set()
    for spot in pool:
        if spot.name not in seen:
            deduped.append(spot)
            seen.add(spot.name)
    return deduped


def build_candidate_spots(city: str, prefs: list[str]) -> list[Spot]:
    spots = collect_spots(city, prefs)
    random.shuffle(spots)
    if prefs:
        preferred = [s for s in spots if s.category in prefs]
        others = [s for s in spots if s.category not in prefs]
        spots = preferred + others
    return spots


def extract_json_object(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped.lower().startswith("json"):
            stripped = stripped[4:].strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("No JSON object found in model output")
    return stripped[start : end + 1]


def build_llm_prompt(req: TripRequest, days: int, spots: list[Spot], weather_notes: list[dict[str, str]]) -> str:
    spots_text = "\n".join(
        f"- {spot.name} | 类别: {spot.category} | 简介: {spot.description} | 门票约: {spot.est_cost} 元"
        for spot in spots
    )
    weather_text = "\n".join(
        f"- 第 {idx + 1} 天: {item['text']} 建议: {item['recommendation']}"
        for idx, item in enumerate(weather_notes)
    )
    prefs = "、".join(req.preferences) if req.preferences else "未指定"
    origin = req.origin_city or "未指定"
    return f"""
你是一个中文旅行规划助手。请为用户生成可执行的旅行行程。

必须满足：
- 只输出 JSON，不要 Markdown，不要代码块，不要解释文字。
- day_plans 的每一天必须从下方候选景点里选取，spot_names 只能使用原始景点名称，不要编造新景点。
- 结合天气参考调整安排，下雨或闷热时优先室内景点。
- 行程要具体，尽量写到“上午/中午/下午/晚上”。
- 语言自然，像资深旅行顾问在给用户建议。

用户信息：
- 目的地：{req.destination_city}
- 出发地：{origin}
- 出发日期：{req.depart_date.isoformat()}
- 回程日期：{req.return_date.isoformat()}
- 天数：{days}
- 出行方式：{req.transport}
- 预算风格：{req.budget_style}
- 偏好：{prefs}

天气参考：
{weather_text}

候选景点：
{spots_text}

请输出如下 JSON 结构：
{{
  "intro": "一句概括这次旅行的总览",
  "day_plans": [
    {{
      "day": 1,
      "title": "第 1 天",
      "summary": "当天行程总述",
      "blocks": [
        {{"time": "上午", "content": "..." }},
        {{"time": "中午", "content": "..." }},
        {{"time": "下午", "content": "..." }},
        {{"time": "晚上", "content": "..." }}
      ],
      "spot_names": ["中山陵", "夫子庙"]
    }}
  ],
  "tips": ["3 到 5 条实用建议"]
}}
""".strip()


def generate_ai_trip_plan(req: TripRequest, days: int, spots: list[Spot], weather_notes: list[dict[str, str]]) -> AITripPlan:
    client = get_llm_client()
    if client is None:
        raise RuntimeError("LLM not configured")

    prompt = build_llm_prompt(req, days, spots, weather_notes)
    logger.info(
        "LLM invoke | model=%s base_url=%s",
        get_model_name(),
        os.getenv("DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
    )
    log_request_summary(req, days, spots, weather_notes, prompt)
    completion = client.chat.completions.create(
        model=get_model_name(),
        messages=[
            {
                "role": "system",
                "content": "你是一个严谨的旅行规划专家，必须遵循 JSON 结构输出要求。",
            },
            {"role": "user", "content": prompt},
        ],
        temperature=0.5,
    )
    content = completion.choices[0].message.content or ""
    logger.info("LLM completion received | chars=%s", len(content))
    data = json.loads(extract_json_object(content))
    parsed = AITripPlan.model_validate(data)
    log_response_summary(content, parsed)
    return parsed


def classify_llm_error(exc: Exception) -> str:
    if isinstance(exc, AuthenticationError):
        return "模型鉴权失败，请检查 DASHSCOPE_API_KEY 是否有效。"
    message = str(exc).strip() or "模型服务调用失败。"
    if "401" in message or "invalid_api_key" in message:
        return "模型鉴权失败，请检查 DASHSCOPE_API_KEY 是否有效。"
    if "429" in message:
        return "模型请求过于频繁，请稍后再试。"
    if "timeout" in message.lower():
        return "模型请求超时，请稍后重试。"
    return message


def get_days(req: TripRequest) -> int:
    days = (req.return_date - req.depart_date).days + 1
    return max(1, days)


def travel_speed_factor(transport: Transport) -> float:
    return {
        "高铁": 1.0,
        "飞机": 0.85,
        "自驾": 0.75,
        "地铁/公交": 1.15,
    }[transport]


def transport_base_cost(transport: Transport, days: int) -> tuple[int, int]:
    if transport == "飞机":
        return 800, 2200
    if transport == "高铁":
        return 260, 1100
    if transport == "自驾":
        return 320, 1400
    return 80, 220


def choose_spots(city: str, prefs: list[str]) -> list[Spot]:
    selected = collect_spots(city, prefs)
    random.shuffle(selected)
    if prefs:
        preferred = [s for s in selected if s.category in prefs]
        others = [s for s in selected if s.category not in prefs]
        selected = preferred + others

    return selected[: max(4, min(7, len(selected)))]


def scenic_image_url(query: str) -> str:
    slug = query.replace(" ", "+")
    return f"https://loremflickr.com/800/520/{slug}"


def weather_for_day(city: str, day_index: int, trip_date: date) -> WeatherNote:
    month = trip_date.month
    seasonal = {
        "春": ("晴间多云", "早晚偏凉，白天舒适，适合城市步行。", "带一件薄外套，优先排户外景点。"),
        "夏": ("高温或阵雨", "湿热感更明显，午后偶尔有降雨。", "带伞、补水、防晒，室内景点放中午。"),
        "秋": ("晴朗干爽", "体感最舒适，适合拍照和长时间步行。", "优先安排公园、城墙、湖景类线路。"),
        "冬": ("偏冷或多风", "气温较低，早晚风感会更明显。", "保暖外套必备，博物馆和古迹可穿插安排。"),
    }

    if month in (3, 4, 5):
        label, text, rec = seasonal["春"]
    elif month in (6, 7, 8):
        label, text, rec = seasonal["夏"]
    elif month in (9, 10, 11):
        label, text, rec = seasonal["秋"]
    else:
        label, text, rec = seasonal["冬"]

    city_hints = {
        "北京": "北京昼夜温差通常更明显，风也会偏干。",
        "上海": "上海临海，湿度偏高，体感会比气温更闷一些。",
        "南京": "南京夏季偏热，梅雨季时建议把室外时间往前挪。",
        "成都": "成都空气湿润，天气多变时更适合灵活穿插室内外安排。",
        "杭州": "杭州在春秋季体感很舒服，雨天也比较常见。",
        "西安": "西安通常比较干，晴天很多，紫外线也不要忽视。",
    }

    offset_words = ["今天", "次日", "第 3 天", "第 4 天", "第 5 天"]
    return WeatherNote(
        title=f"{offset_words[min(day_index, len(offset_words) - 1)]}天气参考",
        text=f"{city}：{label}。{text} {city_hints.get(city, '建议根据当天实际天气微调景点顺序。')}",
        recommendation=rec,
    )


def estimate_budget(
    req: TripRequest,
    days: int,
    spots: list[Spot],
    profile: dict[str, object] | None,
) -> dict[str, int]:
    hotel_daily = int(profile["hotel"]) if profile else 360
    local_daily = int(profile["local"]) if profile else 95

    budget_multiplier = {"经济": 0.85, "舒适": 1.0, "豪华": 1.55}[req.budget_style]
    hotel_total = round(hotel_daily * days * budget_multiplier)
    food_total = round((120 if req.budget_style == "经济" else 180 if req.budget_style == "舒适" else 320) * days)
    local_total = round(local_daily * days * budget_multiplier)
    attraction_total = sum(spot.est_cost for spot in spots)
    transport_low, transport_high = transport_base_cost(req.transport, days)
    transport_total = round(((transport_low + transport_high) / 2) * travel_speed_factor(req.transport) * budget_multiplier)

    total = transport_total + hotel_total + food_total + local_total + attraction_total
    return {
        "交通": transport_total,
        "住宿": hotel_total,
        "餐饮": food_total,
        "市内交通": local_total,
        "门票": attraction_total,
        "总计": total,
    }


def build_day_plans(days: int, spots: list[Spot], preferences: list[str], city: str) -> list[dict[str, object]]:
    if not spots:
        spots = [Spot(f"{city}城市漫步", "自然风光", f"{city} street walk", "用最轻松的方式认识这座城市。", 0)]

    plans: list[dict[str, object]] = []
    available = spots[:]
    for day in range(days):
        daily = []
        for _ in range(2):
            if available:
                daily.append(available.pop(0))
        if not daily:
            daily = random.sample(spots, k=min(2, len(spots)))

        if day == 0 and preferences:
            pref_text = "、".join(preferences[:3])
            morning = f"上午先从{daily[0].name}开始，偏向{pref_text}的主线。"
        else:
            morning = f"上午安排{daily[0].name}，节奏不要太满。"

        lunch = "中午建议去附近老街或商圈解决，保留一点自由度。"
        afternoon = f"下午去{daily[-1].name}，搭配 {daily[-1].description}"
        evening = "晚上适合散步、夜景或小吃收尾。"

        plans.append(
            {
                "day": day + 1,
                "title": f"第 {day + 1} 天",
                "summary": morning,
                "blocks": [
                    {"time": "上午", "content": morning},
                    {"time": "中午", "content": lunch},
                    {"time": "下午", "content": afternoon},
                    {"time": "晚上", "content": evening},
                ],
                "spots": [
                    {
                        "name": s.name,
                        "category": s.category,
                        "description": s.description,
                        "image": scenic_image_url(s.image_query),
                        "ticket": s.est_cost,
                    }
                    for s in daily
                ],
            }
        )
    return plans


def build_day_plans_from_ai(
    ai_plan: AITripPlan,
    candidate_spots: list[Spot],
    city: str,
) -> tuple[list[dict[str, object]], list[Spot]]:
    spot_lookup = {spot.name: spot for spot in candidate_spots}
    fallback_pool = candidate_spots or [Spot(f"{city}城市漫步", "自然风光", f"{city} street walk", "用最轻松的方式认识这座城市。", 0)]
    fallback_index = 0
    used: list[Spot] = []
    seen: set[str] = set()
    plans: list[dict[str, object]] = []

    for day in ai_plan.day_plans:
        daily_spots: list[Spot] = []
        for name in day.spot_names:
            spot = spot_lookup.get(name)
            if spot and spot.name not in {s.name for s in daily_spots}:
                daily_spots.append(spot)

        while len(daily_spots) < 2 and fallback_index < len(fallback_pool):
            spot = fallback_pool[fallback_index]
            fallback_index += 1
            if spot.name not in {s.name for s in daily_spots}:
                daily_spots.append(spot)

        if not daily_spots:
            daily_spots = random.sample(fallback_pool, k=min(2, len(fallback_pool)))

        for spot in daily_spots:
            if spot.name not in seen:
                used.append(spot)
                seen.add(spot.name)

        plans.append(
            {
                "day": day.day,
                "title": day.title,
                "summary": day.summary,
                "blocks": [block.model_dump() for block in day.blocks],
                "spots": [
                    {
                        "name": s.name,
                        "category": s.category,
                        "description": s.description,
                        "image": scenic_image_url(s.image_query),
                        "ticket": s.est_cost,
                    }
                    for s in daily_spots
                ],
            }
        )

    return plans, used


def compose_trip(req: TripRequest) -> dict[str, object]:
    days = get_days(req)
    profile = CITY_PROFILES.get(req.destination_city)
    candidate_spots = collect_spots(req.destination_city, req.preferences)
    weather = [asdict(weather_for_day(req.destination_city, i, req.depart_date)) for i in range(days)]

    logger.info(
        "Compose trip start | destination=%s days=%s candidate_spots=%s",
        req.destination_city,
        days,
        [spot.name for spot in candidate_spots],
    )

    client = get_llm_client()
    if client is None:
        raise RuntimeError("LLM not configured")

    ai_plan = generate_ai_trip_plan(req, days, candidate_spots, weather)
    day_plans, used_spots = build_day_plans_from_ai(ai_plan, candidate_spots, req.destination_city)
    budget = estimate_budget(req, days, used_spots or candidate_spots[:4], profile)
    result = {
        "destination_city": req.destination_city,
        "origin_city": req.origin_city or "未填写",
        "days": days,
        "transport": req.transport,
        "preferences": req.preferences,
        "intro": ai_plan.intro,
        "budget": budget,
        "weather": weather,
        "day_plans": day_plans,
        "tips": ai_plan.tips,
        "llm_provider": "qwen3-max",
    }
    logger.info(
        "Compose trip done | destination=%s intro=%s day_count=%s budget_total=%s",
        req.destination_city,
        redact_text(ai_plan.intro, 160),
        len(day_plans),
        budget["总计"],
    )
    return result


async def stream_trip(req: TripRequest) -> AsyncGenerator[bytes, None]:
    async def emit(event: str, payload: dict[str, object] | list[object] | str):
        data = json.dumps({"event": event, "payload": payload}, ensure_ascii=False)
        return f"data: {data}\n\n".encode("utf-8")

    try:
        trip = await asyncio.to_thread(compose_trip, req)
    except Exception as exc:
        logger.exception(
            "LLM trip generation failed | destination=%s origin=%s",
            req.destination_city,
            req.origin_city or "未填写",
        )
        yield await emit("error", {"message": classify_llm_error(exc)})
        return

    yield await emit("status", {"message": "Qwen3-Max 已生成行程，正在整理结果..."})

    yield await emit(
        "meta",
        {
            "destination": trip["destination_city"],
            "days": trip["days"],
            "transport": trip["transport"],
            "preferences": trip["preferences"],
            "intro": trip["intro"],
        },
    )
    await asyncio.sleep(0.25)

    yield await emit("weather", trip["weather"])
    await asyncio.sleep(0.25)

    yield await emit("budget", trip["budget"])
    await asyncio.sleep(0.25)

    for day in trip["day_plans"]:
        yield await emit("day", day)
        await asyncio.sleep(0.28)

    yield await emit("tips", trip["tips"])
    await asyncio.sleep(0.1)

    yield await emit("done", {"message": "行程生成完成"})


@app.get("/health/llm")
async def health_llm():
    client = get_llm_client()
    if client is None:
        logger.info("LLM health check | configured=false model=%s", get_model_name())
        return JSONResponse(
            {
                "ok": False,
                "configured": False,
                "model": get_model_name(),
                "message": "未配置 DASHSCOPE_API_KEY",
            },
            status_code=503,
        )

    try:
        logger.info("LLM health check | configured=true model=%s", get_model_name())
        client.chat.completions.create(
            model=get_model_name(),
            messages=[
                {"role": "system", "content": "Reply with one word."},
                {"role": "user", "content": "ping"},
            ],
            max_completion_tokens=1,
            temperature=0,
        )
        return JSONResponse(
            {
                "ok": True,
                "configured": True,
                "model": get_model_name(),
                "message": "模型连接正常",
            }
        )
    except Exception as exc:
        logger.exception("LLM health check failed | model=%s", get_model_name())
        return JSONResponse(
            {
                "ok": False,
                "configured": True,
                "model": get_model_name(),
                "message": classify_llm_error(exc),
            },
            status_code=502,
        )


@app.get("/health")
async def health():
    return JSONResponse(
        {
            "ok": True,
            "service": "travel_assistant",
            "message": "service is running",
        }
    )


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return HTMLResponse(TEMPLATE_PATH.read_text(encoding="utf-8"))


@app.post("/api/plan")
async def api_plan(req: TripRequest):
    return StreamingResponse(stream_trip(req), media_type="text/event-stream")
