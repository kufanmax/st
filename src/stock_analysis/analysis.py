import time
from datetime import datetime
import pandas as pd
import baostock as bs
from openai import OpenAI

from .config import Config
from .logger import get_logger


logger = get_logger(__name__)


def generate_trend_report_html(today_df: pd.DataFrame, history_df: pd.DataFrame) -> str:
    """生成热度变化对比报告"""
    if history_df.empty:
        return "<h4>首次运行，无历史数据可对比。</h4>"
    last_date = history_df['date'].max()
    yesterday_df = history_df[history_df['date'] == last_date]
    today_codes = set(today_df['code'])
    yesterday_codes = set(yesterday_df['code'])
    new_stocks = today_df[today_df['code'].isin(today_codes - yesterday_codes)]
    new_html = (
        "<h5>🚀 新晋TOP30</h5><ul>"
        + "".join(
            f"<li><b>{row.get('name', row['code'])}</b> ({row['code']}) - 今日排名: {int(rank) if pd.notna(rank := row.get('rank')) else 'N/A'}</li>"
            for _, row in new_stocks.iterrows()
        )
        + "</ul>" if not new_stocks.empty else ""
    )
    dropped_stocks = yesterday_df[yesterday_df['code'].isin(yesterday_codes - today_codes)]
    dropped_html = (
        "<h5>📉 跌出TOP30</h5><ul>"
        + "".join(
            f"<li><b>{row.get('name', row['code'])}</b> ({row['code']}) - 昨日排名: {int(rank) if pd.notna(rank := row.get('rank')) else 'N/A'}</li>"
            for _, row in dropped_stocks.iterrows()
        )
        + "</ul>" if not dropped_stocks.empty else ""
    )
    changed_html = ""
    if 'rank' in today_df.columns and 'rank' in yesterday_df.columns:
        merged = pd.merge(today_df, yesterday_df, on='code', suffixes=('_today', '_yday'))
        if not merged.empty:
            merged['rank_change'] = merged['rank_yday'] - merged['rank_today']
            changed_ranks = merged[merged['rank_change'] != 0].copy()
            if not changed_ranks.empty:
                def format_rank_change(row):
                    name = row.get('name_today', row.get('name_yday', row['code']))
                    rank_yday, rank_today, rank_change = row.get('rank_yday'), row.get('rank_today'), row.get('rank_change')
                    if pd.notna(rank_yday) and pd.notna(rank_today):
                        arrow = '⬆️' if rank_change > 0 else '⬇️'
                        return f"<li><b>{name}</b>: {int(rank_yday)} → {int(rank_today)} ({arrow}{int(abs(rank_change))})</li>"
                    return ""
                changed_html = (
                    "<h5>📊 排名变化</h5><ul>"
                    + "".join(changed_ranks.sort_values('rank_change', ascending=False).apply(format_rank_change, axis=1))
                    + "</ul>"
                )
    return f"<h4>与 {last_date} 数据对比分析</h4>" + new_html + dropped_html + changed_html


def perform_momentum_analysis(hot_stocks_df: pd.DataFrame, content: str, config: Config) -> str:
    """对热门股票列表进行动量分析，并调用大模型生成总结报告。"""
    logger.info("%s", "="*20 + " 开始执行个股动量分析 " + "="*20)
    logger.info("获取的热门股票数据:\n%s", hot_stocks_df)
    all_stock_data = {}
    lg = bs.login()
    logger.info('login respond error_code: %s', lg.error_code)
    logger.info('login respond error_msg: %s', lg.error_msg)

    for _, row in hot_stocks_df.iterrows():
        code, name = row.get('code'), row.get('name', row.get('code'))
        logger.info("--- 正在分析: %s (%s) ---", code, name)
        try:
            if isinstance(code, str) and len(code) == 8:
                if code.startswith("SH"):
                    full_code = f"sh.{code[2:].lower()}"
                elif code.startswith("SZ"):
                    full_code = f"sz.{code[2:].lower()}"
                else:
                    logger.warning("无效的股票代码: %s", code)
                    continue
            else:
                logger.warning("股票代码 %s 无效，不是8位的格式", code)
                continue
            logger.info("请求的股票代码：%s", full_code)
            stock_data = bs.query_history_k_data_plus(
                full_code,
                fields="date,open,high,low,close,volume",
                start_date="2023-01-01",
                end_date=datetime.now().strftime("%Y-%m-%d"),
                frequency="d",
                adjustflag="3"
            )
            data = stock_data.get_data()
            data['close'] = pd.to_numeric(data['close'], errors='coerce')
            data['open'] = pd.to_numeric(data['open'], errors='coerce')
            data['high'] = pd.to_numeric(data['high'], errors='coerce')
            data['low'] = pd.to_numeric(data['low'], errors='coerce')
            data['volume'] = pd.to_numeric(data['volume'], errors='coerce')
            if len(data) < config.MOMENTUM_N + config.MOMENTUM_MA_PERIOD:
                continue
            data['date'] = pd.to_datetime(data['date'])
            data.set_index('date', inplace=True)
            data['Momentum_10D'] = data['close'].diff(config.MOMENTUM_N)
            data['Acceleration_1D'] = data['Momentum_10D'].diff(1)
            data['Accel_MA_5D'] = data['Acceleration_1D'].rolling(window=config.MOMENTUM_MA_PERIOD).mean()
            latest_data = data[['close', 'Momentum_10D', 'Acceleration_1D', 'Accel_MA_5D']].tail(5).round(2)
            all_stock_data[f"{code} ({name})"] = {"data": latest_data}
            logger.info("  ✅ 数据分析成功")
        except Exception as e:
            logger.error("  ❌ 数据分析失败: %s", e)
        time.sleep(0.5)
    bs.logout()
    if not all_stock_data:
        return "<h4>动量分析报告</h4><p>未能采集到足够的个股数据，无法生成AI分析报告。</p>"
    logger.info("%s", "="*20 + " 正在整合数据并调用大模型 " + "="*20)
    data_string = "\n".join([f"--- 股票: {key} ---\n{value['data'].to_string()}\n" for key, value in all_stock_data.items()])
    final_prompt = f"""
你是一位顶级的市场分析师，擅长从批量数据和财经新闻中快速提炼要点与全局洞察，并将其结合形成深刻的市场解读。
今天的任务是基于以下两部分信息进行全面分析：

1. **最热门股票的最新技术指标数据汇总**：
{data_string}

2. **当日财经新闻热点**：
{content}

### 指标说明：
- 收盘价 (Close): 每日收盘时的价格。
- 10日动量 (Momentum_10D): 过去10天的价格变化，反映短期市场趋势。
- 每日加速度 (Acceleration_1D): 动量的每日变化，体现市场行为的加速或减速。
- 5日加速度均线 (Accel_MA_5D): 每日加速度的5日移动平均值，用于跟踪趋势变化的平滑程度。

### 请完成以下两项任务，并严格按照指定的格式输出：

**任务一：个股分析**
逐一分析上方列表中的每一只股票，结合其技术指标和当日财经新闻中的相关热点，给出简洁的技术动态分析（不超过80字）。分析需体现财经新闻对该股票的潜在影响。
输出格式为：
- [股票代码] ([股票名称]): [结合技术指标和新闻热点的分析]

**任务二：市场总结**
在完成所有个股分析后，请另起一段，以 "--- 市场总体情绪分析报告 ---" 作为标题，输出一份总结报告，包含以下要点：
1. **市场情绪研判**: 当前市场的总体趋势是偏向乐观、悲观还是震荡？结合财经新闻和技术数据，说明判断依据。
2. **共性模式分析**: 市场是否存在一些共性模式？结合财经新闻热点（如宏观经济政策、国际市场动态等）分析这些模式的成因。
3. **板块热点分析**: 总结热门股主要集中在哪些板块或行业？结合财经新闻解读这些板块的表现与市场的主线或题材之间的关系。
4. **焦点个股**: 结合技术指标和财经新闻，识别出3只技术形态最值得关注的股票，并说明推荐理由。
5. **总体建议与风险**
 """
    try:
        if not config.DEEPSEEK_API_KEY or "YOUR_DEEPSEEK_API_KEY" in config.DEEPSEEK_API_KEY:
            logger.warning("未配置有效的DeepSeek API Key，跳过大模型分析。")
            return "<h4>动量分析报告</h4><p>未配置有效的API Key，已跳过大模型分析。</p>"
        logger.info("正在生成AI分析报告，请稍候...")
        client = OpenAI(api_key=config.DEEPSEEK_API_KEY, base_url="https://api.moonshot.cn/v1")
        response = client.chat.completions.create(
            model="kimi-k2-0711-preview",
            messages=[{"role": "user", "content": final_prompt}],
            temperature=0.6,
            max_tokens=8000
        )
        final_report = response.choices[0].message.content.strip()
        report_html = final_report.replace('\n', '<br>')
        logger.info("AI分析报告生成成功。")
        return f"<h4>动量分析与AI总结报告</h4>{report_html}"
    except Exception as e:
        logger.error("生成AI报告失败: %s", e)
        return f"<h4>动量分析报告</h4><p>调用大模型生成报告时发生错误: {e}</p>"


def analyze_consecutive_streaks_html(today_df: pd.DataFrame, history_df: pd.DataFrame, min_streak: int = 3) -> str:
    """分析并生成连续3天及以上上榜的股票报告"""
    if history_df.empty:
        return ""
    logger.info("正在分析连续上榜股票...")
    unique_dates = sorted(pd.to_datetime(history_df['date']).unique(), reverse=True)
    if len(unique_dates) < min_streak:
        return ""
    streaks = []
    for i in range(len(unique_dates) - min_streak + 1):
        recent_dates = unique_dates[i:i + min_streak]
        codes_in_streak = set()
        for date in recent_dates:
            codes_in_streak.update(set(history_df[history_df['date'] == date]['code']))
        streak_stocks = today_df[today_df['code'].isin(codes_in_streak)]
        if not streak_stocks.empty:
            streaks.append(streak_stocks)
    if not streaks:
        return ""
    consecutive_stocks = []
    for streak in streaks:
        consecutive_stocks.append(
            f"<li>🔥 <b>{streak['name'].iloc[0]}</b> ({streak['code'].iloc[0]}) - 今日排名: {int(streak['rank'].iloc[0])}</li>"
        )
    return "<h5>📈 连续3天及以上强势上榜</h5><ul>" + "".join(consecutive_stocks) + "</ul>"
