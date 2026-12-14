#!/usr/bin/env python3
"""Monitor important Binance updates, prioritizing Alpha airdrops."""

from __future__ import annotations

import json
import os
import re
import smtplib
import ssl
import sys
import urllib.error
import urllib.request
from email.message import EmailMessage
from pathlib import Path

from smtp_transport import send_qq_message


ANNOUNCEMENT_API_URL = (
    "https://www.binance.com/bapi/composite/v1/public/cms/article/"
    "list/query?type=1&pageNo=1&pageSize=20"
)
SQUARE_API_URL = (
    "https://www.binance.com/bapi/composite/v2/friendly/pgc/content/"
    "queryUserProfilePageContentsWithFilter?username=binancezh"
    "&timeOffset=-1&filterType=ALL"
)
STATE_FILE = Path("data/seen.json")

NEW_LISTING_KEYWORDS = (
    "首个上线",
    "新币上线",
    "上线新币",
    "独家上线",
    "上线现货",
    "新增现货交易对",
    "开放现货交易",
    "上线合约",
    "开放交易",
    "交易开放",
    "盘前交易",
    "盘前市场",
    "pre-market",
    "new listing",
    "token generation event",
)
PROGRAM_KEYWORDS = (
    "launchpool",
    "hodler",
    "megadrop",
    "launchpad",
)
AIRDROP_KEYWORDS = (
    "空投",
    "airdrop",
    "申领代币",
    "领取代币",
)
ENGLISH_LISTING_PATTERNS = (
    "will list",
    "new listing",
    "tge",
)
TRADING_COMPETITION_KEYWORDS = (
    "交易赛",
    "交易大赛",
    "交易竞赛",
    "交易挑战",
    "交易锦标赛",
    "交易体验赛",
    "pnl 大赛",
    "排行榜开启",
    "冲榜",
    "trading competition",
    "leaderboard",
)
COMPETITION_CONTEXT = ("交易", "合约", "现货", "双币投资", "pnl")
COMPETITION_REWARD = (
    "奖池",
    "排行榜",
    "竞赛",
    "大赛",
    "挑战",
    "瓜分",
    "代币券",
)
ALPHA_CONTEXT = ("币安 alpha", "币安alpha", "binance alpha", "binancealpha")
ALPHA_ACTION = (
    "上线",
    "交易开放",
    "空投",
    "申领",
    "领取",
    "新币",
    "tge",
)
COMPLETED_EVENT_MARKERS = (
    "圆满落幕",
    "活动已结束",
    "现已结束",
    "报名已结束",
    "获奖名单",
    "最终榜单",
    "结果公布",
    "榜单公示期",
    "活动回顾",
    "精彩回放",
    "has ended",
    "recap",
    "空投已结束",
    "领取已结束",
    "申领已结束",
    "领取时间已结束",
    "申领时间已结束",
    "发放完成",
    "已完成发放",
    "has completed",
    "has concluded",
    "distribution completed",
    "claim period has ended",
)
ACTIVE_EVENT_MARKERS = (
    "开启",
    "来袭",
    "即刻",
    "立即报名",
    "开放报名",
    "报名开启",
    "报名参加",
    "正在进行",
    "现推出",
    "可申领",
)
NEW_EVENT_MARKERS = ("新一期", "新一轮", "下一期", "本期新")
ANNOUNCEMENT_EXCLUDED_CATALOG_IDS = {157, 161}
ANNOUNCEMENT_EXCLUDED_CONTEXT = (
    "network upgrade",
    "hard fork",
    "wallet maintenance",
    "scheduled maintenance",
    "scheduled upgrade",
    "tick size",
    "funding rate",
    "leverage",
    "margin tier",
    "contract swap",
    "deposits and withdrawals",
    "deposit and withdrawal",
    "will delist",
    "delisting",
    "removal of",
    "cease support",
    "discontinue",
    "has completed",
    "completes ",
    "has now concluded",
    "winner announcement",
    "winners announced",
    "results announcement",
    "网络升级",
    "硬分叉",
    "钱包维护",
    "系统维护",
    "充值提现",
    "杠杆调整",
    "下架",
    "移除交易对",
)
NON_CRYPTO_LISTING_CONTEXT = (
    "bstocks",
    "tradfi",
    "tokenized securities",
    "stock trading",
    "collateral asset",
)
ANNOUNCEMENT_LISTING_PATTERNS = (
    "will list",
    "new cryptocurrency listing",
    "new trading pair",
    "new trading pairs",
    "adds 1 trading pair",
    "adds trading pair",
    "open trading",
    "新币上线",
    "上线新币",
    "新增交易对",
    "开放交易",
)
ANNOUNCEMENT_COMPETITION_PATTERNS = (
    "trading tournament",
    "trading competition",
    "trading challenge",
    "trade to share",
    "交易赛",
    "交易大赛",
    "交易竞赛",
    "交易挑战",
)
ANNOUNCEMENT_TRADE_CONTEXT = ("trade", "trading", "交易", "现货", "合约")
ANNOUNCEMENT_REWARD_CONTEXT = (
    "prize pool",
    "token voucher",
    "rewards",
    "reward",
    "share $",
    "win up to",
    "瓜分",
    "奖池",
    "代币券",
    "奖励",
)


def fetch_json(url: str, label: str) -> dict:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Clienttype": "web",
            "User-Agent": "Mozilla/5.0 (compatible; BinanceMonitor/2.0)",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.load(response)
    except (
        urllib.error.URLError,
        TimeoutError,
        json.JSONDecodeError,
        OSError,
    ) as exc:
        raise RuntimeError(f"Unable to fetch {label}: {exc}") from exc

    if not isinstance(payload, dict):
        raise RuntimeError(f"{label} returned an unexpected response")
    return payload


def fetch_announcements() -> list[dict[str, object]]:
    payload = fetch_json(ANNOUNCEMENT_API_URL, "Binance announcements")
    catalogs = payload.get("data", {}).get("catalogs", [])
    if not catalogs:
        raise RuntimeError(
            "Binance returned no announcement catalogs; response format may have changed"
        )

    result = []
    seen_codes: set[str] = set()
    for catalog in catalogs:
        catalog_id = int(catalog.get("catalogId") or 0)
        catalog_name = str(catalog.get("catalogName", "币安公告")).strip()
        for article in catalog.get("articles", []):
            code = str(article.get("code", "")).strip()
            title = str(article.get("title", "")).strip()
            if code and title and code not in seen_codes:
                seen_codes.add(code)
                result.append(
                    {
                        "id": code,
                        "catalog_id": catalog_id,
                        "source": f"币安公告 · {catalog_name}",
                        "title": title,
                        "url": f"https://www.binance.com/zh-CN/support/announcement/{code}",
                        "release_date": int(article.get("releaseDate") or 0),
                    }
                )
    if not result:
        raise RuntimeError("No valid announcements found in Binance response")
    return sorted(
        result, key=lambda item: int(item["release_date"]), reverse=True
    )


def fetch_square_posts() -> list[dict[str, str]]:
    payload = fetch_json(SQUARE_API_URL, "Binance Square posts")
    if not payload.get("success"):
        raise RuntimeError(
            f"Binance Square returned error code {payload.get('code', 'unknown')}"
        )

    contents = payload.get("data", {}).get("contents", [])
    if not contents:
        raise RuntimeError(
            "Binance Square returned no posts; response format may have changed"
        )

    result = []
    for post in contents:
        post_id = str(post.get("id", "")).strip()
        text = str(post.get("bodyTextOnly") or post.get("title") or "").strip()
        text = re.sub(r"\s+", " ", text)
        if post_id and text:
            result.append(
                {
                    "id": post_id,
                    "source": "币安Binance华语 · 广场",
                    "title": text,
                    "url": f"https://www.binance.com/zh-CN/square/post/{post_id}",
                }
            )
    if not result:
        raise RuntimeError("No valid Binance Square posts found in response")
    return result


def alpha_airdrop_match_reason(text: str) -> str | None:
    normalized = text.casefold()
    completed = any(marker in normalized for marker in COMPLETED_EVENT_MARKERS)
    active = any(marker in normalized for marker in ACTIVE_EVENT_MARKERS)
    starts_new_event = active and any(
        marker in normalized for marker in NEW_EVENT_MARKERS
    )
    if completed and not starts_new_event:
        return None

    has_alpha = re.search(r"(?<![a-z])alpha(?![a-z])", normalized) is not None
    has_airdrop = any(keyword in normalized for keyword in AIRDROP_KEYWORDS)
    has_claim = any(word in normalized for word in ("申领", "领取")) or (
        re.search(r"\bclaim(?:ing)?\b", normalized) is not None
        and any(word in normalized for word in ("token", "alpha points", "airdrop"))
    )
    competition = any(
        word in normalized
        for word in TRADING_COMPETITION_KEYWORDS + ANNOUNCEMENT_COMPETITION_PATTERNS
    )
    if has_alpha and (has_airdrop or has_claim) and not competition:
        return "Alpha空投"
    return None


def square_post_match_reason(text: str) -> str | None:
    normalized = text.casefold()
    completed = any(marker in normalized for marker in COMPLETED_EVENT_MARKERS)
    starts_new = any(marker in normalized for marker in ACTIVE_EVENT_MARKERS) and any(
        marker in normalized for marker in NEW_EVENT_MARKERS
    )
    if completed and not starts_new:
        return None
    alpha_reason = alpha_airdrop_match_reason(text)
    if alpha_reason:
        return alpha_reason
    if any(keyword in normalized for keyword in PROGRAM_KEYWORDS):
        return "Launchpool/HODLer/Megadrop"
    if any(keyword in normalized for keyword in TRADING_COMPETITION_KEYWORDS):
        return "交易赛"
    if any(keyword in normalized for keyword in AIRDROP_KEYWORDS):
        return "空投/申领"
    if any(word in normalized for word in ALPHA_CONTEXT) and any(
        word in normalized for word in ALPHA_ACTION
    ):
        return "Alpha新币/活动"
    if any(keyword in normalized for keyword in NEW_LISTING_KEYWORDS):
        return "新币上线"
    if any(re.search(rf"\b{re.escape(keyword)}\b", normalized)
           for keyword in ENGLISH_LISTING_PATTERNS):
        return "新币上线"
    if any(word in normalized for word in COMPETITION_CONTEXT) and any(
        word in normalized for word in COMPETITION_REWARD
    ):
        return "交易赛"
    return None


def square_post_is_relevant(text: str) -> bool:
    return square_post_match_reason(text) is not None


def announcement_match_reason(item: dict[str, object]) -> str | None:
    normalized = str(item.get("title", "")).casefold()
    catalog_id = int(item.get("catalog_id") or 0)
    if catalog_id in ANNOUNCEMENT_EXCLUDED_CATALOG_IDS:
        return None
    if any(marker in normalized for marker in ANNOUNCEMENT_EXCLUDED_CONTEXT):
        return None
    if any(marker in normalized for marker in NON_CRYPTO_LISTING_CONTEXT):
        return None

    completed = any(marker in normalized for marker in COMPLETED_EVENT_MARKERS)
    starts_new = any(marker in normalized for marker in ACTIVE_EVENT_MARKERS) and any(
        marker in normalized for marker in NEW_EVENT_MARKERS
    )
    if completed and not starts_new:
        return None
    alpha_reason = alpha_airdrop_match_reason(normalized)
    if alpha_reason:
        return alpha_reason
    if any(marker in normalized for marker in PROGRAM_KEYWORDS):
        return "Launchpool/HODLer/Megadrop"
    has_alpha = any(marker in normalized for marker in ALPHA_CONTEXT)
    has_competition = any(marker in normalized for marker in ANNOUNCEMENT_COMPETITION_PATTERNS)
    has_trade = any(marker in normalized for marker in ANNOUNCEMENT_TRADE_CONTEXT)
    has_reward = any(marker in normalized for marker in ANNOUNCEMENT_REWARD_CONTEXT)
    if has_competition or (has_trade and has_reward):
        return "Alpha交易赛" if has_alpha else "交易赛"
    if any(marker in normalized for marker in AIRDROP_KEYWORDS):
        return "空投/申领"
    if has_alpha and (has_trade or has_reward or "deposit campaign" in normalized):
        return "Alpha活动"
    launches_contract = "will launch" in normalized and any(
        marker in normalized for marker in ("perpetual contract", "spot")
    )
    if catalog_id == 48 and (launches_contract or any(
        marker in normalized for marker in ANNOUNCEMENT_LISTING_PATTERNS
    )):
        return "新币/新交易对"
    return None


def select_announcement_alerts(
    announcements: list[dict[str, object]],
    seen_announcements: set[str],
    announcement_filter_initialized: bool,
) -> list[dict[str, object]]:
    if not announcement_filter_initialized and seen_announcements:
        # During the one-time scope upgrade, keep alerting for the previously
        # monitored new-listing catalog while baselining the other catalogs.
        candidates = [
            item
            for item in announcements
            if item["catalog_id"] == 48 and item["id"] not in seen_announcements
        ]
    elif announcement_filter_initialized:
        candidates = [
            item for item in announcements if item["id"] not in seen_announcements
        ]
    else:
        return []

    alerts = []
    for item in candidates:
        reason = announcement_match_reason(item)
        if reason:
            item["match_reason"] = reason
            alerts.append(item)
    return alerts


def load_state() -> tuple[set[str], set[str], bool, bool]:
    if not STATE_FILE.exists():
        return set(), set(), False, False
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        announcement_codes = data.get(
            "seen_announcement_codes", data.get("seen_codes", [])
        )
        square_initialized = "seen_square_post_ids" in data
        return (
            {str(item) for item in announcement_codes},
            {str(item) for item in data.get("seen_square_post_ids", [])},
            square_initialized,
            data.get("announcement_scope") in {
                "all", "important_v1", "alpha_airdrop_v1", "important_v2_alpha_priority"
            },
        )
    except (OSError, json.JSONDecodeError, AttributeError, TypeError) as exc:
        raise RuntimeError(f"Unable to read {STATE_FILE}: {exc}") from exc


def merge_recent(current: list[str], seen: set[str], limit: int = 300) -> list[str]:
    return list(dict.fromkeys(current + sorted(seen)))[:limit]


def save_state(announcement_codes: list[str], square_post_ids: list[str]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    state = {
        "seen_announcement_codes": announcement_codes[:300],
        "seen_square_post_ids": square_post_ids[:300],
        "announcement_scope": "important_v2_alpha_priority",
    }
    STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def format_airdrop_item(item: dict[str, object]) -> list[str]:
    text = str(item["title"])
    fragments = [part.strip() for part in re.split(r"[。！？!\n；;]", text) if part.strip()]
    time_fragments = [
        part for part in fragments
        if re.search(r"\d{1,2}:\d{2}|\d{1,2}月\d{1,2}日|\d{4}-\d{2}-\d{2}|\bUTC\b|北京时间", part, re.I)
    ]
    points_fragments = [
        part for part in fragments
        if re.search(r"积分|\bpoints?\b|门槛|扣除|消耗", part, re.I)
    ]
    return [
        f"【{item['source']}】",
        "领取时间（原文）：" + ("；".join(time_fragments) or "当前消息未披露，请打开原文确认"),
        "积分门槛/消耗（原文）：" + ("；".join(points_fragments) or "当前消息未披露，请打开原文确认"),
        "完整消息：",
        text,
        f"官方详情：{item['url']}",
        "领取入口请以官方详情及币安 App 的 Alpha 活动页为准。",
        "",
    ]


def send_email(items: list[dict[str, object]], *, test: bool = False) -> None:
    email_address = os.environ.get("QQ_EMAIL", "").strip()
    auth_code = "".join(os.environ.get("QQ_AUTH_CODE", "").split())
    recipient = os.environ.get("TO_EMAIL", "").strip() or email_address
    if not email_address or not auth_code or not recipient:
        raise RuntimeError("QQ_EMAIL, QQ_AUTH_CODE and TO_EMAIL (optional) must be configured")

    message = EmailMessage()
    message["From"] = email_address
    message["To"] = recipient
    if test:
        message["Subject"] = "Binance 监控测试成功"
        message.set_content(
            "GitHub Actions 公告监控已连接 QQ 邮箱 SMTP。\n"
            "监控来源：币安重要公告 + 币安Binance华语广场。\n"
            "优先提醒 Alpha 空投，同时保留普通上币、交易赛和其他空投。\n"
        )
    else:
        alpha_count = sum(item.get("match_reason") == "Alpha空投" for item in items)
        other_count = len(items) - alpha_count
        message["Subject"] = (
            f"Binance Alpha 空投 {alpha_count} 条｜其他动态 {other_count} 条"
            if alpha_count else f"Binance 重要动态（{len(items)} 条）"
        )
        body = [f"Alpha 空投：{alpha_count} 条；其他重要动态：{other_count} 条。", ""]
        ordered = sorted(reversed(items), key=lambda item: item.get("match_reason") != "Alpha空投")
        for item in ordered:
            if item.get("match_reason") == "Alpha空投":
                body.extend(format_airdrop_item(item))
            else:
                body.extend([
                    f"【{item.get('match_reason', '重要动态')} · {item['source']}】",
                    str(item["title"]), str(item["url"]), "",
                ])
        message.set_content("\n".join(body))

    send_qq_message(email_address, auth_code, message)


def main() -> int:
    announcements = fetch_announcements()
    try:
        square_posts = fetch_square_posts()
        square_available = True
    except RuntimeError as exc:
        square_posts = []
        square_available = False
        print(f"WARNING: {exc}; continuing with announcements only", file=sys.stderr)

    (
        seen_announcements,
        seen_square_posts,
        square_initialized,
        announcement_filter_initialized,
    ) = load_state()
    current_announcement_ids = [item["id"] for item in announcements]
    current_square_ids = [item["id"] for item in square_posts]

    if os.environ.get("SEND_TEST_EMAIL", "").lower() == "true":
        send_email([], test=True)
        print("Test email sent successfully")

    alerts: list[dict[str, object]] = select_announcement_alerts(
        announcements, seen_announcements, announcement_filter_initialized
    )
    if announcement_filter_initialized:
        new_announcement_count = sum(
            1 for item in announcements if item["id"] not in seen_announcements
        )
        print(
            f"Checked {new_announcement_count} new announcement(s); "
            f"{len(alerts)} matched the filters"
        )
    elif seen_announcements:
        print(
            f"Initialized the additional announcement catalogs with "
            f"{len(current_announcement_ids)} recent items; no historical alerts sent"
        )
    else:
        print(
            f"Initialized announcement baseline with {len(current_announcement_ids)} items; "
            "no historical announcement alert sent"
        )

    if square_available:
        if square_initialized:
            new_square_posts = [
                item for item in square_posts if item["id"] not in seen_square_posts
            ]
            relevant_posts = []
            for item in new_square_posts:
                reason = square_post_match_reason(item["title"])
                if reason:
                    item["match_reason"] = reason
                    relevant_posts.append(item)
            alerts.extend(relevant_posts)
            print(
                f"Checked {len(new_square_posts)} new Square post(s); "
                f"{len(relevant_posts)} matched the filters"
            )
        else:
            print(
                f"Initialized Binance Square baseline with {len(current_square_ids)} posts; "
                "no historical Square alert sent"
            )

    if alerts:
        send_email(alerts)
        print(f"Sent {len(alerts)} important Binance update(s)")
    else:
        print("No new important Binance updates")

    merged_announcements = merge_recent(current_announcement_ids, seen_announcements)
    merged_square = (
        merge_recent(current_square_ids, seen_square_posts)
        if square_available
        else sorted(seen_square_posts)
    )
    save_state(merged_announcements, merged_square)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
