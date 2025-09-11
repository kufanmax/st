# -*- coding: utf-8 -*-
"""
简化版 信号生成器｜东方财富热股100（AkShare，本地日频，schedule 调度）
- 核心功能：工作日定时执行，生成入场/出场 CSV，并通过 QQ 邮件发送结果
- 此版本为演示，行情与信号计算部分已省略
"""

from pathlib import Path
from datetime import datetime
import schedule
import time
import smtplib
from email.mime.text import MIMEText
from email.header import Header
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication

# ===== 默认配置 =====
DEFAULT_ATS = ("08:20", "14:55")  # 工作日执行时间列表（本机系统时区）
DEFAULT_OUTDIR = Path("./signals")

EMAIL_CONFIG = {
    "enabled": True,
    "from": "1@qq.com",        # 替换为你的QQ邮箱
    "auth_code": "v",         # 替换为你的授权码
    "to": ["1@qq.com"],         # 接收通知的邮箱，可多个
    "smtp_server": "smtp.qq.com",
    "smtp_port": 465,
}


def log(msg: str):
    now = datetime.now().strftime("%H:%M:%S")
    print(f"[{now}] {msg}")


def send_email(subject: str, content: str, attachments=None):
    """发送 HTML 邮件，可附带多个附件"""
    if not EMAIL_CONFIG.get("enabled"):
        return
    attachments = attachments or []
    try:
        msg = MIMEMultipart()
        msg["From"] = Header(EMAIL_CONFIG["from"])
        msg["To"] = Header(",".join(EMAIL_CONFIG["to"]))
        msg["Subject"] = Header(subject, "utf-8")

        # 使用 HTML 正文，美化展示
        msg.attach(MIMEText(content, "html", "utf-8"))

        for fp in attachments:
            p = Path(fp)
            if not p.exists():
                log(f"附件不存在，跳过：{p}")
                continue
            with open(p, "rb") as f:
                part = MIMEApplication(f.read())
            part.add_header('Content-Disposition', 'attachment', filename=('utf-8', '', p.name))
            msg.attach(part)

        server = smtplib.SMTP_SSL(EMAIL_CONFIG["smtp_server"], EMAIL_CONFIG["smtp_port"])
        server.login(EMAIL_CONFIG["from"], EMAIL_CONFIG["auth_code"])
        server.sendmail(EMAIL_CONFIG["from"], EMAIL_CONFIG["to"], msg.as_string())
        server.quit()
        log(f"邮件发送成功 -> {EMAIL_CONFIG['to']}，附件数={len(attachments)}")
    except Exception as e:
        log(f"邮件发送失败：{type(e).__name__}: {e}")


def run_signals(outdir: Path):
    """示例：生成两个空的 CSV 并发送邮件"""
    outdir.mkdir(parents=True, exist_ok=True)
    date_tag = datetime.now().strftime("%Y%m%d")
    entry_path = outdir / f"signals_entry_{date_tag}.csv"
    exit_path = outdir / f"signals_exit_{date_tag}.csv"
    entry_path.write_text("code,name,signal\n", encoding="utf-8-sig")
    exit_path.write_text("code,name,signal\n", encoding="utf-8-sig")
    log(f"入场清单已生成：{entry_path.resolve()}")
    log(f"出场清单已生成：{exit_path.resolve()}")

    # ---- 汇总邮件（入场 + 出场） ----
    try:
        subject = f"信号汇总｜{date_tag}"
        content = (
            f"<h3>信号生成完成</h3>"
            f"<p>入场CSV：{entry_path.resolve()}<br>"
            f"出场CSV：{exit_path.resolve()}</p>"
        )
        send_email(subject, content, attachments=[entry_path, exit_path])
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


def main():
    for at in DEFAULT_ATS:
        schedule_weekdays(at, run_signals, DEFAULT_OUTDIR)
    try:
        while True:
            schedule.run_pending()
            time.sleep(1)
    except KeyboardInterrupt:
        log("收到中断信号，退出 schedule 常驻模式。")


if __name__ == "__main__":
    main()
