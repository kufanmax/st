from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any, Dict, List

from openai import OpenAI
from openai.types.chat.chat_completion import Choice

from .config import Config
from .logger import get_logger

logger = get_logger(__name__)


def _search_impl(arguments: Dict[str, Any]) -> Any:
    if not isinstance(arguments, dict):
        return {"error": "Invalid arguments format."}
    return arguments


def _chat(client: OpenAI, messages: List[Dict[str, str]]) -> Choice:
    completion = client.chat.completions.create(
        model="kimi-k2-0711-preview",
        messages=messages,
        temperature=0.6,
        tools=[{"type": "builtin_function", "function": {"name": "$web_search"}}],
    )
    return completion.choices[0]


def fetch_news(config: Config) -> None:
    """获取财经新闻并保存到指定文件"""
    if not config.DEEPSEEK_API_KEY or "YOUR_DEEPSEEK_API_KEY" in config.DEEPSEEK_API_KEY:
        logger.warning("未配置有效的DeepSeek API Key，跳过新闻获取。")
        return

    yesterday = datetime.now() - timedelta(days=1)
    date_str = yesterday.strftime("%Y年%m月%d日")
    logger.info("准备获取 %s 的财经新闻...", date_str)

    messages = [
        {"role": "system", "content": "你是 Kimi。"},
        {
            "role": "user",
            "content": f"请搜索并汇总 {date_str} 的全球财经新闻，请确保信息来源丰富且涵盖主流媒体和专业分析。",
        },
    ]

    client = OpenAI(api_key=config.DEEPSEEK_API_KEY, base_url=config.DEEPSEEK_BASE_URL)
    finish_reason = None
    while finish_reason is None or finish_reason == "tool_calls":
        choice = _chat(client, messages)
        finish_reason = choice.finish_reason
        if finish_reason == "tool_calls":
            messages.append(choice.message)
            for tool_call in choice.message.tool_calls:
                tool_name = tool_call.function.name
                args = json.loads(tool_call.function.arguments)
                if tool_name == "$web_search":
                    result = _search_impl(args)
                else:
                    result = {"error": f"unable to find tool '{tool_name}'"}
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "name": tool_name,
                        "content": json.dumps(result),
                    }
                )

    news_content = choice.message.content
    with open(config.NEWS_FILE, "w", encoding="utf-8") as file:
        file.write(news_content)
    logger.info("%s 财经新闻已保存到 %s", date_str, config.NEWS_FILE)
