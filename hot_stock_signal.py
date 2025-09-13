# -*- coding: utf-8 -*-
"""
信号生成器｜东方财富热股100（AkShare，本地日频，schedule 调度）
- 每个交易日收盘后运行，输出：入场/出场判定 CSV（signals/ 目录）
- 规则：大势过滤(HS300>MA200 & MA10>MA20)；个股价>MA50&MA200；
       入场=回踩MA20±0.5×ATR且转强；
       出场=初始止损/破MA50/破20日低/Chandelier(3×ATR)/时间止损(≥30日)
- 特性：列名自适配、代码清洗(SZ/SH→6位数字)、A股白名单、接口重试与限速、
       Jupyter兼容参数解析、友好日志、CLI、持仓模板生成、
       schedule：工作日定时执行（默认 08:20,14:55）
- 增强：QQ 邮箱授权码邮件通知（入场/出场 CSV 生成后发送，失败不阻断）
"""

import akshare as ak
import pandas as pd
import numpy as np
from pathlib import Path
from datetime import datetime, time as dtime
import argparse
import sys
import time
import random
import re
import schedule  # pip install schedule
import smtplib
from email.mime.text import MIMEText
from email.header import Header
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication

# ===== 默认配置（可被命令行覆盖） =====
DEFAULT_START = "2022-01-01"      # 历史指标起点（你可用 --start 覆盖）
INDEX_HS300   = "sh000300"
TOP_LIMIT     = 100               # 东方财富热股 TopN
MA20, MA50, MA200 = 20, 50, 200
ATR_LEN   = 14
ATR_SL    = 2.5                   # 初始止损 ATR 倍数
ATR_CHA   = 3.0                   # Chandelier 倍数
TIME_STOP = 30                    # 时间止损 bars
RISK_PCT  = 0.01                  # 单笔风险=净值1%
MAX_POS_PCT = 0.10                # 单票最大仓位上限
DEFAULT_EQUITY = 120_000        # 建议仓位的净值假设
DEFAULT_OUTDIR = "./signals"      # 输出目录
DEFAULT_HOLDINGS = "./holdings.csv"  # 持仓文件（可选）
DEFAULT_SLEEP = 0.25              # 每只股票请求间隔（秒），避免被限流
MAX_RETRY = 2                     # AkShare 接口失败重试次数（除首次外，再试2次）
BACKOFF = 2.0                     # 重试倍增
DEFAULT_ATS = ("08:20", "14:55")  # schedule 到点时间（本机系统时区）

# ===== 邮件配置 =====
EMAIL_CONFIG = {
    "enabled": True,
    "from": "1@qq.com",        # 替换为你的QQ邮箱
    "auth_code": "v", # 替换为你的授权码
    "to": ["1@qq.com"],         # 接收通知的邮箱，可多个
    "smtp_server": "smtp.qq.com",
    "smtp_port": 465
}

# ===== 打印与提示 =====
def log(msg: str):
    """稳健日志（避免非 UTF-8 控制台导致异常）"""
    now = datetime.now().strftime("%H:%M:%S")
    s = f"[{now}] {msg}"
    try:
        print(s)
    except Exception:
        try:
            sys.stdout.buffer.write((s + "\n").encode(sys.stdout.encoding or "utf-8", "replace"))
        except Exception:
            sys.stdout.buffer.write((s + "\n").encode("utf-8", "replace"))

def print_banner():
    print("="*74)
    print(" 东方财富热股100｜入场/出场判定  (AkShare 本地 + 邮件通知) ".center(74, " "))
    print("="*74)

def check_after_close():
    """若在收盘前运行一次性任务，给出友情提示（schedule 定时模式不提示）"""
    now = datetime.now().time()
    if now < dtime(15, 5):
        log("提示：建议在收盘后(15:05 之后)运行，数据更完整。")

# ===== 邮件通知功能 =====
def send_email(subject: str, content: str, attachments=None):
    """
    发送邮件（可带多个附件）
    attachments: 可为 [Path/str, ...]，每个为文件路径
    """
    if not EMAIL_CONFIG.get("enabled"):
        return
    attachments = attachments or []
    try:
        # multipart 邮件体
        msg = MIMEMultipart()
        msg["From"] = Header(EMAIL_CONFIG["from"])
        msg["To"] = Header(",".join(EMAIL_CONFIG["to"]))
        msg["Subject"] = Header(subject, "utf-8")

        # 文本正文，使用 HTML 美化
        msg.attach(MIMEText(content, "html", "utf-8"))

        # 附件
        for fp in attachments:
            p = Path(fp)
            if not p.exists():
                log(f"附件不存在，跳过：{p}")
                continue
            with open(p, "rb") as f:
                part = MIMEApplication(f.read())
            # 兼容中文文件名
            part.add_header('Content-Disposition', 'attachment', filename=('utf-8', '', p.name))
            msg.attach(part)

        server = smtplib.SMTP_SSL(EMAIL_CONFIG["smtp_server"], EMAIL_CONFIG["smtp_port"])
        server.login(EMAIL_CONFIG["from"], EMAIL_CONFIG["auth_code"])
        server.sendmail(EMAIL_CONFIG["from"], EMAIL_CONFIG["to"], msg.as_string())
        server.quit()
        log(f"邮件发送成功 -> {EMAIL_CONFIG['to']}，附件数={len(attachments)}")
    except Exception as e:
        log(f"邮件发送失败：{type(e).__name__}: {e}")

# ===== 重试装饰器 =====
def with_retry(func):
    def wrapper(*args, **kwargs):
        wait = kwargs.pop("_wait", 0.0)
        if wait > 0:
            time.sleep(wait + random.uniform(0, wait*0.3))
        try:
            return func(*args, **kwargs)
        except Exception as e:
            err = e
        w = 0.4
        for _ in range(MAX_RETRY):
            time.sleep(w + random.uniform(0, w*0.25))
            try:
                return func(*args, **kwargs)
            except Exception as e2:
                err = e2
                w *= BACKOFF
                continue
        raise err
    return wrapper

# ===== 列名/时间工具 =====
def _pick_col(df, candidates):
    for c in candidates:
        if c in df.columns:
            return c
    return None

def to_dt(s):
    return pd.to_datetime(s)

# ===== 代码清洗 & A股白名单 =====
def sanitize_code(raw) -> str:
    """把各种格式清洗成 6 位A股代码：
       - '000651' / '651' / '651.0' / '6.51E+02' -> '000651'
       - 'SZ300750' / 'sh600519' / '600519.SH' / '深A000001' -> '300750' / '600519' / '600519' / '000001'
    """
    if raw is None:
        return None
    s = str(raw).strip().upper()

    # 纯数字 1~6 位
    if re.fullmatch(r"\d{1,6}", s):
        return s.zfill(6)

    # 浮点 / 科学计数法 / 含逗号
    try:
        ss = s.replace(",", "")
        n = int(float(ss))
        if 0 < n < 1_000_000:
            return str(n).zfill(6)
    except Exception:
        pass

    # 提取第一个连续 6 位数字
    m = re.search(r"(\d{6})", s)
    if m:
        return m.group(1)

    return None

def get_a_share_whitelist() -> set:
    """A股代码白名单：用于过滤掉非A股（港股/美股/北交所等）"""
    try:
        df = ak.stock_zh_a_spot_em()
        col = "代码" if "代码" in df.columns else ("code" if "code" in df.columns else None)
        if col is None:
            return set()
        codes = df[col].astype(str).str.extract(r'(\d{6})')[0].dropna().unique().tolist()
        return set(codes)
    except Exception:
        return set()

# ===== 指标计算 =====
def calc_atr(df, n=ATR_LEN):
    prev = df['close'].shift(1)
    tr = pd.concat([(df['high']-df['low']).abs(),
                    (df['high']-prev).abs(),
                    (df['low'] -prev).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1/n, adjust=False).mean()

# ===== 数据获取（带重试/自适配） =====
@with_retry
def fetch_hot_rank_em():
    return ak.stock_hot_rank_em()

@with_retry
def fetch_index_daily(symbol):
    return ak.stock_zh_index_daily(symbol=symbol)

@with_retry
def fetch_stock_hist(code, start_yyyymmdd, end_yyyymmdd):
    return ak.stock_zh_a_hist(
        symbol=code, period="daily",
        start_date=start_yyyymmdd, end_date=end_yyyymmdd,
        adjust="qfq"
    )

def get_index_df(symbol=INDEX_HS300, start=DEFAULT_START):
    idx = fetch_index_daily(symbol)
    if idx is None or len(idx) == 0:
        raise RuntimeError(f"{symbol} 指数数据为空（可能限流或接口变动）")
    c_date  = _pick_col(idx, ["date", "日期", "交易日期"])
    c_close = _pick_col(idx, ["close", "收盘", "收盘价", "最新价"])
    if c_date is None or c_close is None:
        raise RuntimeError(f"{symbol} 指数列名无法识别：{list(idx.columns)}")
    idx = idx.rename(columns={c_date: "date", c_close: "close"})
    idx["date"] = pd.to_datetime(idx["date"])
    idx = idx[idx["date"] >= pd.to_datetime(start)].set_index("date").sort_index()
    idx["MA200"] = idx["close"].rolling(MA200).mean()
    idx["MA10"]  = idx["close"].rolling(10).mean()
    idx["MA20"]  = idx["close"].rolling(20).mean()
    idx["mkt_ok"] = (idx["close"] > idx["MA200"]) & (idx["MA10"] > idx["MA20"])
    return idx

def get_hot100_codes(limit=TOP_LIMIT):
    """更稳健：先清洗，再(可选)白名单过滤，并打印样本诊断"""
    df = fetch_hot_rank_em()
    if df is None or len(df) == 0:
        raise RuntimeError("东方财富热股接口返回空表（可能限流）")

    # 列名去空白
    df.columns = [str(c).strip() for c in df.columns]

    code_col = _pick_col(df, ["代码","股票代码","证券代码","code"])
    name_col = _pick_col(df, ["名称","股票名称","证券名称","name"])
    if code_col is None:
        raise RuntimeError(f"未在热股榜中找到‘代码’列，列名列表：{list(df.columns)}")

    df = df.head(limit).copy()
    df["rank"] = range(1, len(df) + 1)  # 保留热股榜原始排名
    df["code"] = df[code_col].apply(sanitize_code)
    df["name"] = df[name_col] if name_col else ""

    # 样本诊断
    try:
        log("热股样本(前10行，原始→清洗)：")
        for raw, code, name in df[[code_col, "code", "name"]].head(10).itertuples(index=False):
            log(f"  raw={raw} -> code={code} name={name}")
    except Exception:
        pass

    df = df.dropna(subset=["code"])
    if len(df) == 0:
        raise RuntimeError("热股榜清洗后为空：无法提取到任何 6 位A股代码（接口字段可能变更）")

    a_whitelist = get_a_share_whitelist()
    if a_whitelist:
        df2 = df[df["code"].isin(a_whitelist)]
        if len(df2) == 0:
            log("警告：白名单过滤后为 0，已回退不过滤（可能 EM 接口变更、含非A股条目）。")
            df = df
        else:
            df = df2

    df = df.drop_duplicates(subset=["code"])
    df = df.sort_values("rank")
    return df[["rank", "code", "name"]].reset_index(drop=True)

def get_stock_df(code, start=DEFAULT_START):
    k = fetch_stock_hist(code, start.replace("-", ""), datetime.today().strftime("%Y%m%d"))
    if k is None or len(k) == 0:
        raise RuntimeError(f"{code} 行情为空（可能代码无数据/接口临时异常/限流）")
    c_date  = _pick_col(k, ["date","日期","交易日期"])
    c_open  = _pick_col(k, ["open","开盘"])
    c_high  = _pick_col(k, ["high","最高"])
    c_low   = _pick_col(k, ["low","最低"])
    c_close = _pick_col(k, ["close","收盘","收盘价","最新价"])
    c_vol   = _pick_col(k, ["volume","成交量"])
    must = [c_date, c_open, c_high, c_low, c_close]
    if any(col is None for col in must):
        raise RuntimeError(f"{code} 列名无法识别：{list(k.columns)}")
    rename_map = {c_date: "date", c_open: "open", c_high: "high", c_low: "low",  c_close: "close"}
    if c_vol: rename_map[c_vol] = "volume"
    k = k.rename(columns=rename_map)
    k["date"] = pd.to_datetime(k["date"])
    cols = ["open","high","low","close"] + (["volume"] if "volume" in k.columns else [])
    k = k[["date"] + cols].set_index("date").sort_index().astype(float)
    k["MA20"] = k["close"].rolling(MA20).mean()
    k["MA50"] = k["close"].rolling(MA50).mean()
    k["MA200"]= k["close"].rolling(MA200).mean()
    k["ATR"]  = calc_atr(k, ATR_LEN)
    k["low20"]= k["close"].rolling(20).min()
    return k.dropna().copy()

# ===== 规则判定 =====
def entry_signal_row(row, prev_close):
    near_ma20 = (row["low"] <= row["MA20"] + 0.5*row["ATR"]) and (row["low"] >= row["MA20"] - 0.5*row["ATR"])
    turn_up   = row["close"] > prev_close
    return bool(near_ma20 and turn_up)

def suggest_position(close, atr, ma50, equity, risk_pct=RISK_PCT, max_pos_pct=MAX_POS_PCT):
    stop_price = max(close - ATR_SL*atr, ma50 - atr)
    per_share_risk = max(close - stop_price, 0.01)
    qty_risk = int(equity * risk_pct / per_share_risk)
    qty_cap  = int(equity * max_pos_pct / close)
    qty = max(0, min(qty_risk, qty_cap))
    pos_pct = round(100.0 * (qty * close) / max(equity, 1), 2)
    return qty, pos_pct, stop_price, per_share_risk

def nearest_trading_date(df, target_date):
    if target_date in df.index:
        return target_date
    later = df.index[df.index >= target_date]
    return later[0] if len(later)>0 else None

def bars_held_since(df, start_dt):
    return int((df.index >= start_dt).sum())

def exit_signal_now(df, entry_price, entry_date):
    today = df.index[-1]
    entry_dt = pd.to_datetime(entry_date)
    entry_dt = nearest_trading_date(df, entry_dt)
    if entry_dt is None or entry_dt not in df.index:
        return dict(signal="ERROR", reason="入场日期不在交易日序列中", details={})
    bars = bars_held_since(df, entry_dt)
    sub = df.loc[entry_dt:]
    price = df.loc[today, "close"]
    atr_now = df.loc[today, "ATR"]
    ma50_now= df.loc[today, "MA50"]
    low20_now=df.loc[today, "low20"]
    peak_close = sub["close"].max()
    atr_entry = df.loc[entry_dt, "ATR"]
    ma50_entry= df.loc[entry_dt, "MA50"]
    init_stop = max(entry_price - ATR_SL*atr_entry, ma50_entry - atr_entry)
    trail_stop= peak_close - ATR_CHA*atr_now
    reasons = []
    if price < init_stop: reasons.append("破初始止损")
    if price < ma50_now:  reasons.append("收盘破MA50")
    if price < low20_now: reasons.append("收盘破20日低")
    if price < trail_stop:reasons.append("破Chandelier追踪")
    if bars >= TIME_STOP: reasons.append(f"时间止损≥{TIME_STOP}日")
    signal = "SELL" if len(reasons)>0 else "HOLD"
    details = dict(today=str(today.date()), price=float(price),
                   init_stop=float(init_stop), ma50=float(ma50_now),
                   low20=float(low20_now), trail=float(trail_stop),
                   bars_held=int(bars), peak_close=float(peak_close))
    return dict(signal=signal, reason=";".join(reasons) if reasons else "规则未触发", details=details)

# ===== 主流程（单次执行）=====
def run_signals(start, outdir: Path, holdings_csv: Path, account_equity: float,
                use_rs60: bool, sleep_secs: float):
    outdir.mkdir(parents=True, exist_ok=True)
    date_tag = datetime.now().strftime("%Y%m%d")

    # 大势
    log("拉取沪深300并计算大势过滤...")
    idx = get_index_df(INDEX_HS300, start=start)
    if len(idx) < 210:
        raise RuntimeError("指数数据不足（请把 START 往前调）")
    mkt_ok = bool(idx["mkt_ok"].iloc[-1])
    log(f"大势过滤：{'通过' if mkt_ok else '未通过'}")

    # 热股池
    log("获取东方财富热股榜...")
    hot = get_hot100_codes(limit=TOP_LIMIT)
    log(f"热股样本数：{len(hot)}")

    results_entry = []
    idx60 = idx["close"].iloc[-60:] if len(idx) >= 60 else None

    # 逐只生成入场信号
    buys = 0
    errors = 0
    log("开始逐只处理（带限速/重试），请稍候...")
    for i, row in enumerate(hot.itertuples(index=False), 1):
        code, name = row.code, getattr(row, "name", "")
        rank = getattr(row, "rank", i)
        try:
            df = get_stock_df(code, start=start)
            if len(df) < 210:
                raise RuntimeError("行情不足，跳过")
            last = df.iloc[-1]
            prev_close = df["close"].iloc[-2]
            # 个股过滤
            basic_ok = (last["close"] > last["MA50"]) and (last["close"] > last["MA200"])
            rs_ok = True
            if use_rs60 and idx60 is not None and len(df) >= 60:
                rs_stock = df["close"].iloc[-1] / df["close"].iloc[-60] - 1
                rs_index = idx60.iloc[-1] / idx60.iloc[0] - 1
                rs_ok = rs_stock > rs_index
            entry_sig = False
            reason = []
            if mkt_ok and basic_ok and rs_ok:
                entry_sig = entry_signal_row(last, prev_close)
            else:
                if not mkt_ok: reason.append("大势不过关")
                if not basic_ok: reason.append("价未站上MA50/MA200")
                if not rs_ok: reason.append("近60日不强于沪深300")
            qty, pos_pct, stop_price, per_share_risk = suggest_position(
                last["close"], last["ATR"], last["MA50"], account_equity
            )
            if entry_sig: buys += 1
            results_entry.append({
                "rank": int(rank),
                "date": df.index[-1].date(),
                "code": code, "name": name,
                "close": round(float(last["close"]), 3),
                "MA20": round(float(last["MA20"]), 3),
                "MA50": round(float(last["MA50"]), 3),
                "ATR14": round(float(last["ATR"]), 3),
                "entry_signal": "BUY" if entry_sig else "NO",
                "reason_if_no": ";".join(reason),
                "suggest_qty": int(qty),
                "suggest_pos_pct": pos_pct,
                "suggest_stop": round(float(stop_price), 3),
                "per_share_risk": round(float(per_share_risk), 3)
            })
        except Exception as e:
            errors += 1
            results_entry.append({
                "rank": int(rank),
                "date": datetime.now().date(),
                "code": code, "name": name,
                "close": np.nan, "MA20": np.nan, "MA50": np.nan, "ATR14": np.nan,
                "entry_signal": "ERROR", "reason_if_no": f"{type(e).__name__}: {e}",
                "suggest_qty": 0, "suggest_pos_pct": 0.0,
                "suggest_stop": np.nan, "per_share_risk": np.nan
            })
        time.sleep(max(sleep_secs, 0) + random.uniform(0, (sleep_secs or 0)*0.3))
        if i % 20 == 0:
            log(f"进度：{i}/{len(hot)} ... 已检测 BUY={buys}, ERROR={errors}")

    df_entry = pd.DataFrame(results_entry).sort_values("rank")
    entry_path = outdir / f"signals_entry_{date_tag}.csv"
    df_entry.to_csv(entry_path, index=False, encoding="utf-8-sig")
    log(f"入场清单已生成：{entry_path.resolve()}  | BUY={buys}, ERROR={errors} | 样本行数={len(df_entry)}")
    df_buy = df_entry[df_entry["entry_signal"] == "BUY"].sort_values("rank")

    # 出场（可选）
    if holdings_csv.exists():
        log(f"检测到持仓文件：{Path(holdings_csv).resolve()}  [存在]，按字符串读取...")
        # 强制按字符串读取，保留前导0
        h = pd.read_csv(holdings_csv, dtype=str, encoding="utf-8-sig")
        # 列名去空白
        h.columns = [str(c).strip() for c in h.columns]

        def getcol(df, candidates):
            for c in candidates:
                if c in df.columns: return c
            raise ValueError(f"缺少列：{candidates}")

        c_code  = getcol(h, ["code","代码","股票代码","证券代码"])
        c_name  = getcol(h, ["name","名称","股票名称"])
        c_entry = getcol(h, ["entry_date","建仓日期","入场日期"])
        c_price = getcol(h, ["entry_price","建仓价格","入场价格"])
        c_shares = getcol(h, ["shares","持仓数量","数量","股数"])

        # 向量化清洗代码列（提取1~6位数字并左侧补零到6位），并复用 sanitize_code
        h[c_code] = (h[c_code].astype(str).str.upper()
                               .str.replace(",", "", regex=False)
                               .apply(sanitize_code)
                               .fillna(""))

        try:
            log("持仓代码样本(前5)： " + ", ".join(h[c_code].head(5).tolist()))
        except Exception:
            pass

        rows_exit = []
        sells = 0
        total_pnl = 0.0
        # 使用 iterrows 避免 itertuples 在中文/特殊列名上的坑
        for _idx, rr in h.iterrows():
            raw_code = rr.get(c_code, "")
            code = raw_code if raw_code else None
            name = str(rr.get(c_name, ""))
            entry_date = str(rr.get(c_entry, "")).strip()
            try:
                entry_price = float(str(rr.get(c_price, "")).replace(",", "").strip())
            except Exception:
                entry_price = np.nan
            try:
                shares = int(float(str(rr.get(c_shares, "0")).replace(",", "").strip()))
            except Exception:
                shares = 0

            if not code or not re.fullmatch(r"\d{6}", code or ""):
                rows_exit.append({
                    "date": datetime.now().date(),
                    "code": str(raw_code), "name": name,
                    "shares": shares,
                    "entry_price": entry_price,
                    "pnl": 0.0,
                    "signal": "ERROR", "reason": "无效代码（未能提取6位数字）",
                }); continue
            if pd.isna(entry_price):
                rows_exit.append({
                    "date": datetime.now().date(),
                    "code": code, "name": name,
                    "shares": shares,
                    "entry_price": entry_price,
                    "pnl": 0.0,
                    "signal": "ERROR", "reason": "入场价格无效",
                }); continue

            try:
                df = get_stock_df(code, start=start)
                res = exit_signal_now(df, entry_price=entry_price, entry_date=entry_date)
                price_now = res["details"].get("price", float('nan'))
                pnl = (price_now - entry_price) * shares if not pd.isna(price_now) else 0.0
                total_pnl += pnl
                if res["signal"] == "SELL": sells += 1
                rows_exit.append({
                    "date": df.index[-1].date(),
                    "code": code, "name": name,
                    "shares": shares,
                    "entry_price": entry_price,
                    "pnl": round(float(pnl), 2),
                    "signal": res["signal"],
                    "reason": res["reason"],
                    **res["details"]
                })
            except Exception as e:
                rows_exit.append({
                    "date": datetime.now().date(),
                    "code": code, "name": name,
                    "shares": shares,
                    "entry_price": entry_price,
                    "pnl": 0.0,
                    "signal": "ERROR", "reason": f"{type(e).__name__}: {e}"
                })
            time.sleep(max(sleep_secs, 0) * 0.5)

        df_exit = pd.DataFrame(rows_exit)
        exit_path = outdir / f"signals_exit_{date_tag}.csv"
        df_exit.to_csv(exit_path, index=False, encoding="utf-8-sig")
        log(f"出场清单已生成：{exit_path.resolve()}  | SELL={sells} | 总盈亏={total_pnl:.2f}")
    else:
        log(f"未检测到 holdings.csv（查找路径：{Path(holdings_csv).resolve()}），跳过出场判定。")
        log("可在同目录创建 holdings.csv，列包含：code,name,entry_date(YYYY-MM-DD),entry_price,shares")

    log("全部完成。")
    # ---- 统一汇总邮件（入场 + 出场） ----
    try:
        attachments = []
        summary_lines = []

        # 入场
        if 'entry_path' in locals():
            attachments.append(entry_path)
            summary_lines.append(f"入场CSV：{entry_path.resolve()}")
            summary_lines.append(f"BUY 数量：{buys}；生成行数：{len(df_entry)}")
        else:
            summary_lines.append("入场CSV：未生成")

        # 出场（可能无 holdings）
        if holdings_csv.exists() and 'exit_path' in locals():
            attachments.append(exit_path)
            summary_lines.append(f"出场CSV：{exit_path.resolve()}")
            try:
                summary_lines.append(f"SELL 数量：{sells}；总盈亏：{total_pnl:.2f}")
            except NameError:
                pass
        else:
            summary_lines.append("出场CSV：未生成/未提供持仓")

        subject = f"信号汇总｜{date_tag}｜入场{buys} 出场{locals().get('sells', 0)}"

        buy_html = ""
        if not df_buy.empty:
            items = "".join(
                f"<li>{int(r.rank)}. <code>{r.code}</code> {r.name} ✅</li>"
                for r in df_buy.itertuples()
            )
            buy_html = f"<h4>BUY 信号（{len(df_buy)}）</h4><ul>{items}</ul>"
        else:
            buy_html = "<p>暂无 BUY 信号</p>"

        content = "<br>".join(summary_lines) + buy_html

        # 一封邮件发送两个 CSV 作为附件
        send_email(subject, content, attachments=attachments)
    except Exception as e:
        log(f"汇总邮件发送失败（不中断）：{type(e).__name__}: {e}")

# ===== schedule：工作日定时执行 =====
def schedule_weekdays(at_time: str, job_func, *job_args, **job_kwargs):
    schedule.every().monday.at(at_time).do(job_func, *job_args, **job_kwargs)
    schedule.every().tuesday.at(at_time).do(job_func, *job_args, **job_kwargs)
    schedule.every().wednesday.at(at_time).do(job_func, *job_args, **job_kwargs)
    schedule.every().thursday.at(at_time).do(job_func, *job_args, **job_kwargs)
    schedule.every().friday.at(at_time).do(job_func, *job_args, **job_kwargs)
    log(f"已用 schedule 安排工作日 {at_time} 执行。进程将常驻，按 Ctrl+C 退出。")

def job_wrapper(start, outdir, holdings_csv, equity, rs60, sleep_secs):
    print_banner()
    try:
        run_signals(
            start=start,
            outdir=Path(outdir),
            holdings_csv=Path(holdings_csv),
            account_equity=equity,
            use_rs60=rs60,
            sleep_secs=sleep_secs
        )
    except Exception as e:
        log(f"执行出错：{type(e).__name__}: {e}")

# ===== CLI =====
def make_template(path: Path):
    tpl = ("code,name,entry_date,entry_price,shares\n"
           "600519,贵州茅台,2024-07-01,1420.00,100\n"
           "000651,格力电器,2024-08-15,37.50,1000\n")
    path.write_text(tpl, encoding="utf-8-sig")
    log(f"已生成持仓模板：{path.resolve()}")

def parse_args():
    p = argparse.ArgumentParser(
        description="东方财富热股100 入场/出场判定（AkShare 本地 + 邮件通知 + schedule 定时）",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter
    )
    p.add_argument("--start", default=DEFAULT_START, help="历史指标起点（YYYY-MM-DD）")
    p.add_argument("--equity", type=float, default=DEFAULT_EQUITY, help="账户净值（用于建议仓位）")
    p.add_argument("--outdir", default=DEFAULT_OUTDIR, help="输出目录")
    p.add_argument("--holdings", default=DEFAULT_HOLDINGS, help="持仓CSV路径（可选）")
    p.add_argument("--rs60", action="store_true", help="启用近60日强于沪深300过滤")
    p.add_argument("--sleep", type=float, default=DEFAULT_SLEEP, help="每票之间的休眠秒数（防限流）")
    p.add_argument("--make-template", action="store_true", help="生成 holdings.csv 模板并退出")
    p.add_argument("--schedule", action="store_true", help="使用 schedule 常驻定时（工作日执行）")
    p.add_argument("--at", default=",".join(DEFAULT_ATS), help="工作日执行时间（HH:MM，逗号分隔，本地时区）")
    args, _unknown = p.parse_known_args()
    return args

def main():
    args = parse_args()
    if args.make_template:
        make_template(Path(args.holdings))
        sys.exit(0)

    if args.schedule:
        ats = [t.strip() for t in str(args.at).split(",") if t.strip()]
        for at in ats:
            schedule_weekdays(
                at_time=at,
                job_func=job_wrapper,
                start=args.start,
                outdir=args.outdir,
                holdings_csv=args.holdings,
                equity=args.equity,
                rs60=args.rs60,
                sleep_secs=args.sleep
            )
        try:
            while True:
                schedule.run_pending()
                time.sleep(1)
        except KeyboardInterrupt:
            log("收到中断信号，退出 schedule 常驻模式。")
    else:
        print_banner()
        check_after_close()
        try:
            run_signals(
                start=args.start,
                outdir=Path(args.outdir),
                holdings_csv=Path(args.holdings),
                account_equity=args.equity,
                use_rs60=args.rs60,
                sleep_secs=args.sleep
            )
        except Exception as e:
            log(f"发生错误：{type(e).__name__}: {e}")
            sys.exit(1)

if __name__ == "__main__":
    main()
