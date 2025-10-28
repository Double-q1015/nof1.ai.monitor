"""
定时任务调度模块
负责管理定时获取持仓数据和监控任务
"""
import logging
import schedule
import time
from typing import Optional, List, Dict, Any
from datetime import datetime

from position_fetcher import PositionDataFetcher
from trade_analyzer import TradeAnalyzer
from wechat_notifier import WeChatNotifier
from email_notifier import EmailNotifier


class TradingMonitor:
    """交易监控器"""
    
    def __init__(self, api_url: str, notification_type: str = 'wechat', 
                 monitored_models: Optional[List[str]] = None, 
                 save_history_data: bool = False,
                 webhook_url: str = None,
                 smtp_config: dict = None):
        """
        初始化交易监控器
        
        Args:
            api_url: API接口地址
            notification_type: 通知类型 ('wechat' 或 'email')
            monitored_models: 要监控的模型列表，None表示监控所有模型
            save_history_data: 是否保存历史数据到data目录，默认为False
            webhook_url: 企业微信机器人webhook地址（仅当notification_type='wechat'时需要）
            smtp_config: SMTP配置字典（仅当notification_type='email'时需要）
        """
        self.api_url = api_url
        self.notification_type = notification_type
        self.monitored_models = monitored_models
        
        # 初始化各个组件
        self.position_fetcher = PositionDataFetcher(api_url, save_history_data)
        self.trade_analyzer = TradeAnalyzer()
        self.notifier = self._create_notifier(notification_type, webhook_url, smtp_config)
        
        # 设置日志
        self.logger = logging.getLogger(__name__)
        
        # 设置定时任务
        self._setup_schedule()
    
    def _create_notifier(self, notification_type: str, webhook_url: str = None, 
                         smtp_config: dict = None):
        """
        根据配置创建通知器
        
        Args:
            notification_type: 通知类型
            webhook_url: 企业微信webhook地址
            smtp_config: SMTP配置
            
        Returns:
            通知器实例
        """
        if notification_type == 'wechat':
            if not webhook_url:
                raise ValueError("使用企业微信通知时必须提供webhook_url")
            return WeChatNotifier(webhook_url)
        elif notification_type == 'email':
            if not smtp_config:
                raise ValueError("使用邮件通知时必须提供smtp_config")
            return EmailNotifier(**smtp_config)
        else:
            raise ValueError(f"不支持的通知类型: {notification_type}")
    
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
                
                # 首次运行，发送当前持仓状态通知
                initial_notification = self._generate_initial_notification(current_data)
                if initial_notification:
                    self.logger.info("发送首次运行通知，显示当前持仓状态")
                    self.notifier.send_trade_notification(initial_notification)
                    self.logger.info("首次运行通知发送完成")
                
                # 将当前数据重命名为历史数据，为下次比较做准备
                self.position_fetcher.rename_current_to_last()
                self.logger.info("监控任务执行完成（首次运行）")
                return
            
            # 4. 数据完整性校验
            last_model_count = len(last_data.get('positions', []))
            current_model_count = len(current_data.get('positions', []))
            
            self.logger.info(f"开始分析持仓变化，上次数据包含 {last_model_count} 个模型")
            self.logger.info(f"当前数据包含 {current_model_count} 个模型")
            
            # 检查数据完整性：如果当前模型的模型数量显著减少（超过30%），可能是数据不完整
            if last_model_count > 0 and current_model_count < last_model_count * 0.7:
                self.logger.warning(
                    f"检测到当前数据可能不完整：模型数量从 {last_model_count} 降为 {current_model_count} "
                    f"（减少 {((last_model_count - current_model_count) / last_model_count * 100):.1f}%）"
                )
                self.logger.warning("跳过本次监控以避免误报，保留上次的完整数据")
                # 不重命名，保持last.json为上次的完整数据
                return
            
            # 5. 分析持仓变化
            trades = self.trade_analyzer.analyze_position_changes(
                last_data, current_data, self.monitored_models
            )
            
            # 6. 如果有交易变化，发送通知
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
            
            # 7. 将当前数据重命名为历史数据（只有在成功处理数据后才重命名）
            self.position_fetcher.rename_current_to_last()
            
            self.logger.info("监控任务执行完成")
            
        except Exception as e:
            self.logger.error(f"执行监控任务时发生错误: {e}")
    
    def _generate_initial_notification(self, current_data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        生成首次运行时的初始通知
        
        Args:
            current_data: 当前持仓数据
            
        Returns:
            初始通知列表
        """
        initial_trades = []
        
        try:
            positions = current_data.get('positions', [])
            
            for position in positions:
                model_id = position.get('id', 'unknown')
                
                # 跳过黑名单模型
                excluded_models = ['buynhold_btc']
                if model_id in excluded_models:
                    continue
                
                # 如果指定了监控模型列表，只处理指定的模型
                if self.monitored_models and model_id not in self.monitored_models:
                    continue
                
                model_positions = position.get('positions', {})
                
                # 遍历该模型的每个持仓
                for symbol, pos in model_positions.items():
                    quantity = pos.get('quantity', 0)
                    leverage = pos.get('leverage', 0)
                    entry_price = pos.get('entry_price', 0)
                    current_price = pos.get('current_price', 0)
                    unrealized_pnl = pos.get('unrealized_pnl', 0)
                    
                    # 格式化消息
                    pnl_emoji = "📈" if unrealized_pnl >= 0 else "📉"
                    pnl_sign = "+" if unrealized_pnl >= 0 else ""
                    
                    message = (
                        f"{model_id} {symbol} 当前持仓状态: "
                        f"数量={quantity}, 杠杆={leverage}x, "
                        f"进入价={entry_price}, 当前价={current_price}, "
                        f"浮动盈亏={pnl_sign}{unrealized_pnl:.2f}"
                    )
                    
                    initial_trades.append({
                        'model_id': model_id,
                        'type': 'initial_status',
                        'message': message
                    })
            
            # 如果没有任何持仓，发送一条提示消息
            if not initial_trades:
                initial_trades.append({
                    'model_id': 'system',
                    'type': 'initial_status',
                    'message': '当前无任何持仓'
                })
            
        except Exception as e:
            self.logger.error(f"生成初始通知时发生错误: {e}")
        
        return initial_trades
    
    def start_monitoring(self):
        """
        开始监控
        启动定时任务并持续运行
        """
        self.logger.info("开始启动交易监控系统")
        
        # 发送启动通知
        try:
            if self.notification_type == 'wechat':
                # 企业微信启动通知
                startup_message = (
                    "🚀 **AI交易监控系统启动**\n\n"
                    f"⏰ 启动时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                    f"🔗 API地址: {self.api_url}\n"
                    f"👀 监控模型: {', '.join(self.monitored_models) if self.monitored_models else '全部模型'}\n\n"
                    "✅ 系统已开始监控，将每分钟检查一次持仓变化"
                )
                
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
            elif self.notification_type == 'email':
                # 邮件启动通知（通过测试消息发送）
                self.logger.info("邮件通知模式下跳过启动通知")
                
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
            if self.notification_type == 'wechat':
                shutdown_message = (
                    "🛑 **AI交易监控系统关闭**\n\n"
                    f"⏰ 关闭时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
                    "系统已安全关闭"
                )
                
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
                
                self.logger.info("关闭通知发送成功")
            elif self.notification_type == 'email':
                # 邮件通知模式下跳过关闭通知
                self.logger.info("邮件通知模式下跳过关闭通知")
            
        except Exception as e:
            self.logger.warning(f"发送关闭通知时发生错误: {e}")
    
    def _send_error_notification(self, error_message: str):
        """发送错误通知"""
        try:
            if self.notification_type == 'wechat':
                error_notification = (
                    "❌ **AI交易监控系统错误**\n\n"
                    f"⏰ 错误时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                    f"🚨 错误信息: {error_message}\n\n"
                    "请检查系统状态"
                )
                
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
                
                self.logger.info("错误通知发送成功")
            elif self.notification_type == 'email':
                # 邮件通知模式下记录错误但不过度通知
                self.logger.info(f"邮件通知模式下，错误已记录: {error_message}")
            
        except Exception as e:
            self.logger.error(f"发送错误通知时发生错误: {e}")
    
    def test_notification(self):
        """测试通知功能"""
        self.logger.info("测试通知功能")
        return self.notifier.send_test_message()
