import os
import smtplib
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.header import Header
from email.utils import formataddr
import pandas as pd

from .config import Config
from .logger import get_logger


logger = get_logger(__name__)


def send_email(trend_report_html: str, consecutive_report_html: str, momentum_report_html: str, config: Config) -> None:
    """邮件通知模块，支持发送两个附件"""
    today_str = pd.Timestamp.now().strftime("%Y-%m-%d")
    subject = f'股票热度与动量多维分析报告 - {today_str}'
    msg = MIMEMultipart()
    msg['From'] = formataddr(["数据助手", config.SENDER_EMAIL])
    msg['To'] = formataddr(["分析师", config.RECEIVER_EMAIL])
    msg['Subject'] = Header(subject, 'utf-8')
    html_body = f"""
    <html><head><style>
        body {{ font-family: Arial, sans-serif; line-height: 1.6; }}
        h3, h4, h5 {{ color: #333; border-bottom: 1px solid #eee; padding-bottom: 5px;}}
        ul {{ list-style-type: none; padding-left: 0; }}
        li {{ background-color: #f4f4f4; margin: 5px 0; padding: 10px; border-radius: 5px; }}
        b {{ color: #0056b3; }}
        .report-section {{ margin-bottom: 30px; }}
    </style></head><body>
        <h3>股票热度与动量多维分析报告</h3>
        <p>数据更新时间：{pd.Timestamp.now().strftime('%Y-%m-%d %H:%M')}</p>
        <div class="report-section">{consecutive_report_html}</div>
        <div class="report-section">{trend_report_html}</div>
        <div class="report-section">{momentum_report_html}</div>
        <hr><p>附件包含<b>完整历史数据</b>与<b>相关新闻</b>，请查收。</p>
    </body></html>"""
    msg.attach(MIMEText(html_body, 'html', 'utf-8'))
    if os.path.exists(config.HISTORY_FILE):
        with open(config.HISTORY_FILE, 'rb') as f:
            excel_part = MIMEApplication(f.read())
        excel_part.add_header('Content-Disposition', 'attachment', filename=os.path.basename(config.HISTORY_FILE))
        msg.attach(excel_part)
    if os.path.exists(config.NEWS_FILE):
        logger.info("正在添加附件: %s", config.NEWS_FILE)
        with open(config.NEWS_FILE, 'rb') as f:
            txt_part = MIMEApplication(f.read(), _subtype="plain")
        txt_part.add_header('Content-Disposition', 'attachment', filename=os.path.basename(config.NEWS_FILE))
        msg.attach(txt_part)
    else:
        logger.warning("附件文件 %s 不存在，已跳过。", config.NEWS_FILE)
    try:
        logger.info("正在连接邮件服务器并发送邮件...")
        with smtplib.SMTP_SSL('smtp.qq.com', 465) as smtp:
            smtp.login(config.SENDER_EMAIL, config.SENDER_PASSWORD)
            smtp.sendmail(config.SENDER_EMAIL, config.RECEIVER_EMAIL, msg.as_string())
        logger.info("邮件发送成功！")
    except Exception as e:
        logger.error("邮件发送失败，错误: %s", e)
