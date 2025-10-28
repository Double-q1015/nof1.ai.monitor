"""
邮件通知模块
负责通过SMTP发送交易变化通知邮件
"""
import json
import logging
import smtplib
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.header import Header


class EmailNotifier:
    """邮件通知器"""
    
    def __init__(self, smtp_host: str, smtp_port: int, smtp_user: str, 
                 smtp_password: str, from_addr: str, to_addrs: List[str],
                 use_tls: bool = True):
        """
        初始化邮件通知器
        
        Args:
            smtp_host: SMTP服务器地址
            smtp_port: SMTP服务器端口
            smtp_user: SMTP用户名
            smtp_password: SMTP密码
            from_addr: 发件人地址
            to_addrs: 收件人地址列表
            use_tls: 是否使用TLS加密，默认为True
        """
        self.smtp_host = smtp_host
        self.smtp_port = smtp_port
        self.smtp_user = smtp_user
        self.smtp_password = smtp_password
        self.from_addr = from_addr
        self.to_addrs = to_addrs
        self.use_tls = use_tls
        self.logger = logging.getLogger(__name__)
    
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
            is_initial = any(trade.get('type') == 'initial_status' for trade in trades)
            subject, content = self._generate_notification_content(trades, is_initial=is_initial)
            
            # 发送邮件
            success = self._send_email(subject, content)
            
            if success:
                if is_initial:
                    self.logger.info(f"成功发送初始持仓状态邮件，包含 {len(trades)} 个持仓")
                else:
                    self.logger.info(f"成功发送交易通知邮件，包含 {len(trades)} 个交易变化")
            else:
                self.logger.error("发送交易通知邮件失败")
            
            return success
            
        except Exception as e:
            self.logger.error(f"发送交易通知时发生错误: {e}")
            return False
    
    def _generate_notification_content(self, trades: List[Dict[str, Any]], is_initial: bool = False) -> Tuple[str, str]:
        """
        生成通知内容
        
        Args:
            trades: 交易变化列表
            is_initial: 是否为初始持仓状态通知
            
        Returns:
            (主题, 内容) 元组
        """
        # 标题
        if is_initial:
            subject = f"📊 AI交易监控 - 当前持仓状态 ({len(trades)}个持仓)"
            title = "📊 <strong>AI交易监控 - 当前持仓状态</strong>"
            summary = f"<p>📋 当前共有 {len(trades)} 个持仓:</p>"
        else:
            subject = f"🚨 AI交易监控提醒 - {len(trades)}个交易变化"
            title = "🚨 <strong>AI交易监控提醒</strong>"
            summary = f"<p>📊 检测到 {len(trades)} 个交易变化:</p>"
        
        # HTML内容
        content_lines = [
            "<!DOCTYPE html>",
            "<html><head><meta charset='utf-8'></head><body>",
            f"<h2>{title}</h2>",
            f"<p>⏰ 时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>",
            summary,
            "<hr>"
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
            content_lines.append(f"<h3>🤖 <strong>{model_id}</strong> <a href='{model_link}'>查看持仓</a></h3>")
            
            content_lines.append("<ul>")
            for trade in model_trades:
                trade_type = trade.get('type', 'unknown')
                message = trade.get('message', '')
                
                # 根据交易类型选择emoji
                if trade_type == 'position_opened':
                    emoji = "🟢"
                    color = "#008000"
                elif trade_type == 'position_closed':
                    emoji = "🔴"
                    color = "#FF0000"
                elif trade_type == 'position_changed':
                    action = trade.get('action', '')
                    if action == '买入':
                        emoji = "📈"
                        color = "#0066CC"
                    elif action == '卖出':
                        emoji = "📉"
                        color = "#CC0000"
                    else:
                        emoji = "⚙️"
                        color = "#666666"
                elif trade_type == 'tp_changed':
                    emoji = "🎯"
                    color = "#FF6600"
                elif trade_type == 'sl_changed':
                    emoji = "🛡️"
                    color = "#FF3366"
                elif trade_type == 'model_added':
                    emoji = "🆕"
                    color = "#00AA00"
                elif trade_type == 'model_removed':
                    emoji = "❌"
                    color = "#AA0000"
                elif trade_type == 'initial_status':
                    emoji = "📊"
                    color = "#4A86E8"
                else:
                    emoji = "ℹ️"
                    color = "#666666"
                
                content_lines.append(f"  <li><span style='color:{color}'>{emoji}</span> {message}</li>")
            
            content_lines.append("</ul>")
            content_lines.append("<hr>")
        
        content_lines.append("</body></html>")
        
        content = "\n".join(content_lines)
        
        # 生成纯文本内容（作为备选）
        if is_initial:
            text_lines = [
                "📊 AI交易监控 - 当前持仓状态",
                f"⏰ 时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                f"📋 当前共有 {len(trades)} 个持仓:",
                ""
            ]
        else:
            text_lines = [
                "🚨 AI交易监控提醒",
                f"⏰ 时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                f"📊 检测到 {len(trades)} 个交易变化:",
                ""
            ]
        
        for model_id, model_trades in trades_by_model.items():
            model_link = self._get_model_link(model_id)
            text_lines.append(f"🤖 {model_id} - 查看持仓: {model_link}")
            
            for trade in model_trades:
                trade_type = trade.get('type', 'unknown')
                message = trade.get('message', '')
                
                if trade_type == 'position_opened':
                    emoji = "🟢"
                elif trade_type == 'position_closed':
                    emoji = "🔴"
                elif trade_type == 'position_changed':
                    action = trade.get('action', '')
                    if action == '买入':
                        emoji = "📈"
                    elif action == '卖出':
                        emoji = "📉"
                    else:
                        emoji = "⚙️"
                elif trade_type == 'tp_changed':
                    emoji = "🎯"
                elif trade_type == 'sl_changed':
                    emoji = "🛡️"
                elif trade_type == 'model_added':
                    emoji = "🆕"
                elif trade_type == 'model_removed':
                    emoji = "❌"
                elif trade_type == 'initial_status':
                    emoji = "📊"
                else:
                    emoji = "ℹ️"
                
                text_lines.append(f"  {emoji} {message}")
            
            text_lines.append("")
        
        text_content = "\n".join(text_lines)
        
        return subject, (text_content, content)
    
    def _send_email(self, subject: str, content: Tuple[str, str]) -> bool:
        """
        发送邮件
        
        Args:
            subject: 邮件主题
            content: (纯文本内容, HTML内容) 元组
            
        Returns:
            发送成功返回True，失败返回False
        """
        try:
            text_content, html_content = content
            
            # 创建邮件对象
            msg = MIMEMultipart('alternative')
            msg['Subject'] = Header(subject, 'utf-8')
            
            # 设置 From 字段，使用标准格式："名称 <邮箱地址>"
            # 使用英文名称避免编码问题
            from_name = 'AI Trading Monitor'
            msg['From'] = f"{from_name} <{self.from_addr}>"
            
            # 设置 To 字段（只显示第一个收件人）
            msg['To'] = self.to_addrs[0] if self.to_addrs else ''
            
            # 设置其他邮件头，避免被识别为垃圾邮件
            msg['X-Priority'] = '3'
            msg['X-MSMail-Priority'] = 'Normal'
            msg['X-Mailer'] = 'AI Trading Monitor v1.0'
            msg['Date'] = datetime.now().strftime('%a, %d %b %Y %H:%M:%S +0800')
            
            # 添加纯文本和HTML内容
            part1 = MIMEText(text_content, 'plain', 'utf-8')
            part2 = MIMEText(html_content, 'html', 'utf-8')
            msg.attach(part1)
            msg.attach(part2)
            
            # 连接SMTP服务器并发送
            # 端口465使用SSL直接连接，其他端口使用TLS升级
            if self.smtp_port == 465:
                # 使用SSL端口（465）
                server = smtplib.SMTP_SSL(self.smtp_host, self.smtp_port)
            else:
                # 使用普通端口（25, 587等）
                server = smtplib.SMTP(self.smtp_host, self.smtp_port)
                if self.use_tls:
                    server.starttls()
            
            server.login(self.smtp_user, self.smtp_password)
            
            # 发送一封邮件给所有收件人（sendmail的参数包含所有收件人）
            server.sendmail(self.from_addr, self.to_addrs, msg.as_string())
            
            server.quit()
            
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
        发送测试邮件
        
        Returns:
            发送成功返回True，失败返回False
        """
        try:
            subject = "🧪 AI交易监控系统测试"
            
            text_content = (
                "🧪 AI交易监控系统测试\n\n"
                "✅ 系统运行正常\n"
                f"⏰ 测试时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
                "如果您收到此邮件，说明通知功能配置正确！"
            )
            
            html_content = (
                "<!DOCTYPE html>"
                "<html><head><meta charset='utf-8'></head><body>"
                "<h2>🧪 <strong>AI交易监控系统测试</strong></h2>"
                "<p>✅ 系统运行正常</p>"
                f"<p>⏰ 测试时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>"
                "<p>如果您收到此邮件，说明通知功能配置正确！</p>"
                "</body></html>"
            )
            
            return self._send_email(subject, (text_content, html_content))
            
        except Exception as e:
            self.logger.error(f"发送测试邮件时发生错误: {e}")
            return False
