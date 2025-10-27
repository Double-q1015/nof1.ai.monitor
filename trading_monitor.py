"""
定时任务调度模块
负责管理定时获取持仓数据和监控任务
"""
import logging
import schedule
import time
from typing import Optional, List
from datetime import datetime

from position_fetcher import PositionDataFetcher
from trade_analyzer import TradeAnalyzer
from wechat_notifier import WeChatNotifier
from email_notifier import EmailNotifier


class TradingMonitor:
    """交易监控器"""
    
    def __init__(self, api_url: str, monitored_models: Optional[List[str]] = None, 
                 save_history_data: bool = False,
                 # 企业微信参数
                 webhook_url: Optional[str] = None,
                 # 邮件参数
                 smtp_host: Optional[str] = None,
                 smtp_port: int = 587,
                 smtp_use_tls: bool = True,
                 sender_email: Optional[str] = None,
                 sender_password: Optional[str] = None,
                 recipient_emails: Optional[List[str]] = None,
                 # 代理参数
                 enable_proxy: bool = False,
                 proxy_type: str = 'socks5',
                 proxy_host: str = '127.0.0.1',
                 proxy_port: int = 1080,
                 proxy_username: str = '',
                 proxy_password: str = ''):
        """
        初始化交易监控器
        
        Args:
            api_url: API接口地址
            monitored_models: 要监控的模型列表，None表示监控所有模型
            save_history_data: 是否保存历史数据到data目录，默认为False
            webhook_url: 企业微信机器人webhook地址（企业微信通知必需）
            smtp_host: SMTP服务器地址（邮件通知必需）
            smtp_port: SMTP服务器端口（邮件通知）
            smtp_use_tls: 是否使用TLS加密（邮件通知）
            sender_email: 发送邮箱地址（邮件通知必需）
            sender_password: 发送邮箱密码（邮件通知必需）
            recipient_emails: 接收邮箱地址列表（邮件通知必需）
            enable_proxy: 是否启用代理
            proxy_type: 代理类型
            proxy_host: 代理主机地址
            proxy_port: 代理端口
            proxy_username: 代理用户名
            proxy_password: 代理密码
        """
        self.api_url = api_url
        self.monitored_models = monitored_models
        
        # 初始化日志（必须在其他使用logger的方法之前）
        self.logger = logging.getLogger(__name__)
        
        # 代理配置
        self.enable_proxy = enable_proxy
        self.proxy_config = {
            'type': proxy_type,
            'host': proxy_host,
            'port': proxy_port,
            'username': proxy_username,
            'password': proxy_password
        }
        
        # 初始化各个组件
        self.position_fetcher = PositionDataFetcher(
            api_url, 
            save_history_data,
            enable_proxy=self.enable_proxy,
            proxy_config=self.proxy_config
        )
        self.trade_analyzer = TradeAnalyzer()
        
        # 设置代理配置用于通知器
        self.notifier_proxies = self._get_proxies_for_notifier()
        
        # 根据提供的参数初始化通知器
        if webhook_url:
            self.notifier = WeChatNotifier(webhook_url, proxies=self.notifier_proxies)
            self.notification_type = 'wechat'
        elif smtp_host and sender_email and sender_password and recipient_emails:
            self.notifier = EmailNotifier(
                smtp_host=smtp_host,
                smtp_port=smtp_port,
                smtp_use_tls=smtp_use_tls,
                sender_email=sender_email,
                sender_password=sender_password,
                recipient_emails=recipient_emails,
                proxies=self.notifier_proxies
            )
            self.notification_type = 'email'
        else:
            raise ValueError("必须提供webhook_url（企业微信）或smtp配置（邮件）之一")
    
    def _get_proxies_for_notifier(self):
        """获取通知器使用的代理配置"""
        if not self.enable_proxy:
            return None
        
        try:
            proxy_type = self.proxy_config.get('type', 'socks5')
            proxy_host = self.proxy_config.get('host', '127.0.0.1')
            proxy_port = self.proxy_config.get('port', 1080)
            proxy_username = self.proxy_config.get('username', '')
            proxy_password = self.proxy_config.get('password', '')
            
            # 构建代理URL
            if proxy_username and proxy_password:
                proxy_url = f"{proxy_type}://{proxy_username}:{proxy_password}@{proxy_host}:{proxy_port}"
            else:
                proxy_url = f"{proxy_type}://{proxy_host}:{proxy_port}"
            
            return {
                'http': proxy_url,
                'https': proxy_url
            }
            
        except Exception as e:
            self.logger.error(f"获取通知器代理配置失败: {e}")
            return None
        
        # 设置定时任务
        self._setup_schedule()
    
    def _setup_schedule(self):
        """设置定时任务"""
        # 每分钟执行一次监控任务
        schedule.every().minute.do(self._monitor_task)
        
        self.logger.info("定时任务已设置：每分钟执行一次监控")
    
    def _monitor_task(self):
        """
        监控任务主函数
        每分钟执行一次，获取持仓数据并分析变化
        """
        try:
            self.logger.info("开始执行监控任务")
            
            # 1. 获取当前持仓数据
            current_data = self.position_fetcher.fetch_positions()
            if not current_data:
                self.logger.info("获取持仓数据失败或为空，跳过本次监控")
                return
            
            # 2. 保存当前数据
            if not self.position_fetcher.save_positions(current_data, "current.json"):
                self.logger.error("保存当前持仓数据失败")
                return
            
            # 3. 检查是否存在上次数据
            last_data = self.position_fetcher.load_positions("last.json")
            if not last_data:
                self.logger.info("首次运行，无历史数据可比较")
                # 将当前数据重命名为历史数据，为下次比较做准备
                self.position_fetcher.rename_current_to_last()
                self.logger.info("监控任务执行完成（首次运行）")
                return
            
            # 4. 分析持仓变化
            self.logger.info(f"开始分析持仓变化，上次数据包含 {len(last_data.get('positions', []))} 个模型")
            self.logger.info(f"当前数据包含 {len(current_data.get('positions', []))} 个模型")
            
            trades = self.trade_analyzer.analyze_position_changes(
                last_data, current_data, self.monitored_models
            )
            
            # 5. 如果有交易变化，发送通知
            if trades:
                self.logger.info(f"检测到 {len(trades)} 个交易变化，准备发送通知")
                
                # 打印交易摘要到日志
                summary = self.trade_analyzer.generate_trade_summary(trades)
                self.logger.info(f"交易详情:\n{summary}")
                
                # 发送通知
                if self.notifier.send_trade_notification(trades):
                    self.logger.info("交易通知发送成功")
                else:
                    self.logger.error("交易通知发送失败")
            else:
                self.logger.info("无交易变化")
            
            # 6. 将当前数据重命名为历史数据（只有在成功处理数据后才重命名）
            self.position_fetcher.rename_current_to_last()
            
            self.logger.info("监控任务执行完成")
            
        except Exception as e:
            self.logger.error(f"执行监控任务时发生错误: {e}")
    
    def start_monitoring(self):
        """
        开始监控
        启动定时任务并持续运行
        """
        self.logger.info("开始启动交易监控系统")
        
        # 发送启动通知
        try:
            startup_message = (
                "🚀 **AI交易监控系统启动**\n\n"
                f"⏰ 启动时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                f"🔗 API地址: {self.api_url}\n"
                f"👀 监控模型: {', '.join(self.monitored_models) if self.monitored_models else '全部模型'}\n\n"
                "✅ 系统已开始监控，将每分钟检查一次持仓变化"
            )
            
            if self.notification_type == 'wechat':
                # 企业微信通知
                message_data = {
                    "msgtype": "markdown",
                    "markdown": {
                        "content": startup_message
                    }
                }
                
                import requests
                response = requests.post(
                    self.notifier.webhook_url,
                    json=message_data,
                    headers={'Content-Type': 'application/json'},
                    timeout=10
                )
                
                if response.status_code == 200:
                    self.logger.info("启动通知发送成功")
                else:
                    self.logger.warning("启动通知发送失败")
            else:
                # 邮件通知（对于启动通知，邮件通知器可能需要额外的测试功能）
                # 暂时跳过邮件启动通知，只在交易变化时发送
                self.logger.info("邮件通知模式下，启动通知已跳过")
                
        except Exception as e:
            self.logger.warning(f"发送启动通知时发生错误: {e}")
        
        # 开始定时任务循环
        self.logger.info("定时任务循环已启动")
        try:
            while True:
                schedule.run_pending()
                time.sleep(1)
        except KeyboardInterrupt:
            self.logger.info("收到停止信号，正在关闭监控系统...")
            self._send_shutdown_notification()
        except Exception as e:
            self.logger.error(f"监控系统运行时发生错误: {e}")
            self._send_error_notification(str(e))
    
    def _send_shutdown_notification(self):
        """发送关闭通知"""
        try:
            shutdown_message = (
                "🛑 **AI交易监控系统关闭**\n\n"
                f"⏰ 关闭时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
                "系统已安全关闭"
            )
            
            if self.notification_type == 'wechat':
                # 企业微信通知
                message_data = {
                    "msgtype": "markdown",
                    "markdown": {
                        "content": shutdown_message
                    }
                }
                
                import requests
                requests.post(
                    self.notifier.webhook_url,
                    json=message_data,
                    headers={'Content-Type': 'application/json'},
                    timeout=10
                )
            else:
                # 邮件通知（关闭通知暂时跳过）
                pass
            
            self.logger.info("关闭通知发送成功")
            
        except Exception as e:
            self.logger.warning(f"发送关闭通知时发生错误: {e}")
    
    def _send_error_notification(self, error_message: str):
        """发送错误通知"""
        try:
            error_notification = (
                "❌ **AI交易监控系统错误**\n\n"
                f"⏰ 错误时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                f"🚨 错误信息: {error_message}\n\n"
                "请检查系统状态"
            )
            
            if self.notification_type == 'wechat':
                # 企业微信通知
                message_data = {
                    "msgtype": "markdown",
                    "markdown": {
                        "content": error_notification
                    }
                }
                
                import requests
                requests.post(
                    self.notifier.webhook_url,
                    json=message_data,
                    headers={'Content-Type': 'application/json'},
                    timeout=10
                )
            else:
                # 邮件通知（错误通知暂时跳过）
                pass
            
            self.logger.info("错误通知发送成功")
            
        except Exception as e:
            self.logger.error(f"发送错误通知时发生错误: {e}")
    
    def test_notification(self):
        """测试通知功能"""
        self.logger.info("测试通知功能")
        return self.notifier.send_test_message()
