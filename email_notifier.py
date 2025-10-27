"""
邮件通知模块
负责发送交易变化通知到邮箱
"""
import smtplib
import logging
import socks
import socket
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Dict, Any, List, Optional
from datetime import datetime


class EmailNotifier:
    """邮件通知器"""
    
    def __init__(self, smtp_host: str, smtp_port: int, smtp_use_tls: bool,
                 sender_email: str, sender_password: str, recipient_emails: List[str],
                 proxies: Optional[Dict] = None):
        """
        初始化邮件通知器
        
        Args:
            smtp_host: SMTP服务器地址
            smtp_port: SMTP服务器端口
            smtp_use_tls: 是否使用TLS加密
            sender_email: 发送邮箱地址
            sender_password: 发送邮箱密码或授权码
            recipient_emails: 接收邮箱地址列表
            proxies: 代理配置（目前不适用于SMTP，仅用于兼容性）
        """
        self.smtp_host = smtp_host
        self.smtp_port = smtp_port
        self.smtp_use_tls = smtp_use_tls
        self.sender_email = sender_email
        self.sender_password = sender_password
        self.recipient_emails = recipient_emails
        self.proxies = proxies
        self.logger = logging.getLogger(__name__)
        
        # SMTP使用代理需要特殊处理
        # 注意：SMTP代理支持较复杂，目前先记录代理配置但暂不应用
        if self.proxies:
            self.logger.info("代理配置已接收，但SMTP当前不支持通过SOCKS代理")
    
    def _get_model_link(self, model_id: str) -> str:
        """
        获取模型持仓页面链接
        
        Args:
            model_id: 模型ID
            
        Returns:
            模型持仓页面链接
        """
        return f"https://nof1.ai/models/{model_id}"
    
    def send_trade_notification(self, trades: List[Dict[str, Any]]) -> bool:
        """
        发送交易通知
        
        Args:
            trades: 交易变化列表
            
        Returns:
            发送成功返回True，失败返回False
        """
        if not trades:
            self.logger.info("无交易变化，跳过通知")
            return True
        
        try:
            # 生成通知内容
            subject = f"🚨 AI交易监控提醒 - 检测到 {len(trades)} 个交易变化"
            html_content = self._generate_notification_html(trades)
            text_content = self._generate_notification_text(trades)
            
            # 发送消息
            success = self._send_message(subject, html_content, text_content)
            
            if success:
                self.logger.info(f"成功发送交易通知，包含 {len(trades)} 个交易变化")
            else:
                self.logger.error("发送交易通知失败")
            
            return success
            
        except Exception as e:
            self.logger.error(f"发送交易通知时发生错误: {e}")
            return False
    
    def _generate_notification_html(self, trades: List[Dict[str, Any]]) -> str:
        """
        生成HTML格式的通知内容
        
        Args:
            trades: 交易变化列表
            
        Returns:
            HTML格式的通知内容
        """
        html = """
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="UTF-8">
            <style>
                body {
                    font-family: Arial, sans-serif;
                    line-height: 1.6;
                    color: #333;
                }
                .header {
                    background-color: #f44336;
                    color: white;
                    padding: 20px;
                    border-radius: 5px;
                }
                .content {
                    margin: 20px 0;
                }
                .model-section {
                    margin: 20px 0;
                    padding: 15px;
                    background-color: #f9f9f9;
                    border-left: 4px solid #2196F3;
                }
                .model-name {
                    font-weight: bold;
                    font-size: 1.1em;
                    margin-bottom: 10px;
                }
                .model-name a {
                    color: #2196F3;
                    text-decoration: none;
                }
                .trade-item {
                    margin: 8px 0;
                    padding: 8px;
                    background-color: white;
                    border-radius: 3px;
                }
                .emoji {
                    font-size: 1.2em;
                }
                .footer {
                    margin-top: 30px;
                    padding-top: 20px;
                    border-top: 1px solid #ddd;
                    color: #888;
                    font-size: 0.9em;
                }
            </style>
        </head>
        <body>
        """
        
        # 标题
        html += f"""
        <div class="header">
            <h1>🚨 AI交易监控提醒</h1>
            <p>⏰ 时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
            <p>📊 检测到 {len(trades)} 个交易变化:</p>
        </div>
        """
        
        # 按模型分组显示交易
        trades_by_model = {}
        for trade in trades:
            model_id = trade.get('model_id', 'unknown')
            if model_id not in trades_by_model:
                trades_by_model[model_id] = []
            trades_by_model[model_id].append(trade)
        
        # 生成每个模型的交易信息
        html += '<div class="content">'
        for model_id, model_trades in trades_by_model.items():
            model_link = self._get_model_link(model_id)
            html += f"""
            <div class="model-section">
                <div class="model-name">🤖 <a href="{model_link}" target="_blank">{model_id}</a></div>
            """
            
            for trade in model_trades:
                trade_type = trade.get('type', 'unknown')
                message = trade.get('message', '')
                
                # 根据交易类型选择emoji
                emoji = self._get_emoji_for_trade(trade_type, trade)
                
                html += f'<div class="trade-item"><span class="emoji">{emoji}</span> {message}</div>'
            
            html += '</div>'
        
        html += '</div>'
        
        # 页脚
        html += f"""
        <div class="footer">
            <p>此消息由 AI交易监控系统自动发送</p>
            <p>系统地址: <a href="https://nof1.ai/">nof1.ai Alpha Arena</a></p>
        </div>
        </body>
        </html>
        """
        
        return html
    
    def _generate_notification_text(self, trades: List[Dict[str, Any]]) -> str:
        """
        生成纯文本格式的通知内容
        
        Args:
            trades: 交易变化列表
            
        Returns:
            纯文本格式的通知内容
        """
        # 标题
        content_lines = [
            "🚨 AI交易监控提醒",
            f"⏰ 时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
            f"📊 检测到 {len(trades)} 个交易变化:",
            ""
        ]
        
        # 按模型分组显示交易
        trades_by_model = {}
        for trade in trades:
            model_id = trade.get('model_id', 'unknown')
            if model_id not in trades_by_model:
                trades_by_model[model_id] = []
            trades_by_model[model_id].append(trade)
        
        # 生成每个模型的交易信息
        for model_id, model_trades in trades_by_model.items():
            model_link = self._get_model_link(model_id)
            content_lines.append(f"🤖 {model_id} [查看持仓: {model_link}]")
            
            for trade in model_trades:
                trade_type = trade.get('type', 'unknown')
                message = trade.get('message', '')
                
                # 根据交易类型选择emoji
                emoji = self._get_emoji_for_trade(trade_type, trade)
                
                content_lines.append(f"  {emoji} {message}")
            
            content_lines.append("")  # 空行分隔
        
        return "\n".join(content_lines)
    
    def _get_emoji_for_trade(self, trade_type: str, trade: Dict[str, Any]) -> str:
        """
        根据交易类型获取对应的emoji
        
        Args:
            trade_type: 交易类型
            trade: 交易详情
            
        Returns:
            emoji字符串
        """
        if trade_type == 'position_opened':
            return "🟢"
        elif trade_type == 'position_closed':
            return "🔴"
        elif trade_type == 'position_changed':
            action = trade.get('action', '')
            if '加仓买多' in action or '调整买多' in action:
                return "📈"
            elif '加仓卖空' in action or '调整卖空' in action:
                return "📉"
            else:
                return "⚙️"
        elif trade_type == 'model_added':
            return "🆕"
        elif trade_type == 'model_removed':
            return "❌"
        else:
            return "ℹ️"
    
    def _send_message(self, subject: str, html_content: str, text_content: str) -> bool:
        """
        发送邮件
        
        Args:
            subject: 邮件主题
            html_content: HTML内容
            text_content: 纯文本内容
            
        Returns:
            发送成功返回True，失败返回False
        """
        try:
            # 创建邮件消息
            msg = MIMEMultipart('alternative')
            msg['Subject'] = subject
            msg['From'] = self.sender_email
            msg['To'] = ', '.join(self.recipient_emails)
            
            # 添加纯文本和HTML内容
            part1 = MIMEText(text_content, 'plain', 'utf-8')
            part2 = MIMEText(html_content, 'html', 'utf-8')
            msg.attach(part1)
            msg.attach(part2)
            
            # 连接SMTP服务器并发送
            with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                if self.smtp_use_tls:
                    server.starttls()
                
                server.login(self.sender_email, self.sender_password)
                server.send_message(msg)
            
            self.logger.info("邮件发送成功")
            return True
                
        except smtplib.SMTPException as e:
            self.logger.error(f"发送邮件时SMTP错误: {e}")
            return False
        except Exception as e:
            self.logger.error(f"发送邮件时发生未知错误: {e}")
            return False
    
    def send_test_message(self) -> bool:
        """
        发送测试消息
        
        Returns:
            发送成功返回True，失败返回False
        """
        try:
            subject = "🧪 AI交易监控系统测试"
            html_content = f"""
            <!DOCTYPE html>
            <html>
            <head>
                <meta charset="UTF-8">
                <style>
                    body {{
                        font-family: Arial, sans-serif;
                        line-height: 1.6;
                        color: #333;
                    }}
                    .header {{
                        background-color: #4CAF50;
                        color: white;
                        padding: 20px;
                        border-radius: 5px;
                    }}
                </style>
            </head>
            <body>
                <div class="header">
                    <h1>🧪 AI交易监控系统测试</h1>
                    <p>✅ 系统运行正常</p>
                    <p>⏰ 测试时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
                    <p>如果您收到此消息，说明邮件通知功能配置正确！</p>
                </div>
            </body>
            </html>
            """
            
            text_content = f"""
🧪 AI交易监控系统测试

✅ 系统运行正常
⏰ 测试时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

如果您收到此消息，说明邮件通知功能配置正确！
            """
            
            return self._send_message(subject, html_content, text_content)
            
        except Exception as e:
            self.logger.error(f"发送测试消息时发生错误: {e}")
            return False

