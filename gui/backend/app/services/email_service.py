"""
邮件发送服务
支持 SMTP 发送邮箱验证链接。
当 SMTP 未配置时，退化为日志输出（开发模式）。
"""
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Optional
from loguru import logger

from app.core.config import settings


def _get_smtp_config():
    """获取 SMTP 配置（从环境变量 / settings 读取）"""
    return {
        "host": getattr(settings, "SMTP_HOST", None),
        "port": getattr(settings, "SMTP_PORT", 587),
        "username": getattr(settings, "SMTP_USERNAME", None),
        "password": getattr(settings, "SMTP_PASSWORD", None),
        "from_email": getattr(settings, "SMTP_FROM_EMAIL", None) or getattr(settings, "SMTP_USERNAME", None),
        "from_name": getattr(settings, "SMTP_FROM_NAME", settings.PROJECT_NAME),
        "use_tls": getattr(settings, "SMTP_USE_TLS", True),
    }


def is_smtp_configured() -> bool:
    """检查 SMTP 是否已配置"""
    cfg = _get_smtp_config()
    return bool(cfg["host"] and cfg["username"] and cfg["password"])


def send_email(
    to_email: str,
    subject: str,
    html_body: str,
    text_body: Optional[str] = None,
) -> bool:
    """
    发送邮件。
    返回 True 表示发送成功，False 表示失败或未配置 SMTP。
    """
    cfg = _get_smtp_config()

    if not cfg["host"] or not cfg["username"] or not cfg["password"]:
        logger.info(f"[EMAIL-DEV] SMTP 未配置，跳过发送。收件人: {to_email}, 主题: {subject}")
        logger.info(f"[EMAIL-DEV] 邮件内容: {text_body or html_body[:200]}")
        return False

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"{cfg['from_name']} <{cfg['from_email']}>"
    msg["To"] = to_email

    if text_body:
        msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    try:
        if cfg["use_tls"]:
            server = smtplib.SMTP(cfg["host"], cfg["port"])
            server.starttls()
        else:
            server = smtplib.SMTP_SSL(cfg["host"], cfg["port"])

        server.login(cfg["username"], cfg["password"])
        server.sendmail(cfg["from_email"], [to_email], msg.as_string())
        server.quit()
        logger.info(f"邮件发送成功: {to_email} - {subject}")
        return True
    except Exception as e:
        logger.error(f"邮件发送失败: {to_email} - {e}")
        return False


def send_verification_email(
    to_email: str,
    username: str,
    verify_token: str,
    frontend_base_url: str = "http://localhost:3001",
) -> bool:
    """发送邮箱验证邮件"""
    verify_url = f"{frontend_base_url}/verify-email?token={verify_token}"

    subject = f"[{settings.PROJECT_NAME}] 邮箱验证"

    html_body = f"""
    <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
        <h2 style="color: #1a56db;">邮箱验证</h2>
        <p>您好 <strong>{username}</strong>，</p>
        <p>感谢您注册 {settings.PROJECT_NAME}。请点击下面的按钮验证您的邮箱地址：</p>
        <div style="text-align: center; margin: 30px 0;">
            <a href="{verify_url}"
               style="background-color: #1a56db; color: white; padding: 12px 24px;
                      text-decoration: none; border-radius: 6px; font-size: 16px;">
                验证邮箱
            </a>
        </div>
        <p style="color: #666; font-size: 14px;">
            如果按钮无法点击，请复制以下链接到浏览器：<br>
            <a href="{verify_url}" style="color: #1a56db;">{verify_url}</a>
        </p>
        <p style="color: #999; font-size: 12px;">
            此链接 {settings.EMAIL_VERIFY_TOKEN_EXPIRE_HOURS} 小时内有效。
            如果您没有注册账号，请忽略此邮件。
        </p>
        <hr style="border: none; border-top: 1px solid #eee; margin: 20px 0;">
        <p style="color: #999; font-size: 12px; text-align: center;">
            {settings.PROJECT_NAME} &copy; 2026
        </p>
    </div>
    """

    text_body = (
        f"您好 {username}，\n\n"
        f"请访问以下链接验证您的邮箱：\n{verify_url}\n\n"
        f"此链接 {settings.EMAIL_VERIFY_TOKEN_EXPIRE_HOURS} 小时内有效。\n"
        f"如果您没有注册账号，请忽略此邮件。"
    )

    return send_email(to_email, subject, html_body, text_body)
