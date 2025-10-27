#!/usr/bin/env python3
"""
AI交易监控系统主程序
监控AI大模型的加密货币交易行为，并在有变化时发送企业微信通知或者邮件通知
"""
import os
import sys
import logging
import argparse
from typing import Optional, List
from dotenv import load_dotenv

from trading_monitor import TradingMonitor


def setup_logging(log_level: str = "INFO"):
    """
    设置日志配置
    
    Args:
        log_level: 日志级别
    """
    # 创建日志目录
    log_dir = "logs"
    if not os.path.exists(log_dir):
        os.makedirs(log_dir)
    
    # 配置日志格式
    log_format = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    
    # 设置日志级别
    numeric_level = getattr(logging, log_level.upper(), None)
    if not isinstance(numeric_level, int):
        raise ValueError(f'Invalid log level: {log_level}')
    
    # 配置日志
    logging.basicConfig(
        level=numeric_level,
        format=log_format,
        handlers=[
            logging.FileHandler(f'{log_dir}/trading_monitor.log', encoding='utf-8'),
            logging.StreamHandler(sys.stdout)
        ]
    )


def load_config() -> dict:
    """
    加载配置文件
    
    Returns:
        配置字典
    """
    # 尝试加载.env文件
    env_file = ".env"
    if not os.path.exists(env_file):
        env_file = "env.example"
        print(f"警告: 未找到 {env_file} 文件，使用示例配置文件")
        print("请复制 env.example 为 .env 并配置正确的参数")
    
    load_dotenv(env_file)
    
    # 获取基本配置
    config = {
        'notification_type': os.getenv('NOTIFICATION_TYPE', 'wechat'),
        'monitored_models': os.getenv('MONITORED_MODELS', ''),
        'api_url': os.getenv('API_URL', 'https://nof1.ai/api/account-totals'),
        'log_level': os.getenv('LOG_LEVEL', 'INFO'),
        'save_history_data': os.getenv('SAVE_HISTORY_DATA', 'False').lower() == 'true',
        # 代理配置
        'enable_proxy': os.getenv('ENABLE_PROXY', 'False').lower() == 'true',
        'proxy_type': os.getenv('PROXY_TYPE', 'socks5'),
        'proxy_host': os.getenv('PROXY_HOST', '127.0.0.1'),
        'proxy_port': int(os.getenv('PROXY_PORT', '1080')),
        'proxy_username': os.getenv('PROXY_USERNAME', ''),
        'proxy_password': os.getenv('PROXY_PASSWORD', '')
    }
    
    # 根据通知类型加载不同的配置
    notification_type = config['notification_type'].lower()
    
    if notification_type == 'wechat':
        # 企业微信配置
        config['webhook_url'] = os.getenv('WECHAT_WEBHOOK_URL')
        
        if not config['webhook_url']:
            raise ValueError("NOTIFICATION_TYPE为wechat时，WECHAT_WEBHOOK_URL配置项不能为空")
        
        if not config['webhook_url'].startswith('https://qyapi.weixin.qq.com'):
            raise ValueError("WECHAT_WEBHOOK_URL 必须是有效的企业微信机器人webhook地址")
    
    elif notification_type == 'email':
        # 邮件配置
        config['smtp_host'] = os.getenv('SMTP_HOST')
        config['smtp_port'] = int(os.getenv('SMTP_PORT', '587'))
        config['smtp_use_tls'] = os.getenv('SMTP_USE_TLS', 'True').lower() == 'true'
        config['sender_email'] = os.getenv('SENDER_EMAIL')
        config['sender_password'] = os.getenv('SENDER_PASSWORD')
        config['recipient_emails'] = os.getenv('RECIPIENT_EMAILS')
        
        # 验证必需配置
        required_keys = ['smtp_host', 'sender_email', 'sender_password', 'recipient_emails']
        for key in required_keys:
            if not config[key]:
                raise ValueError(f"NOTIFICATION_TYPE为email时，{key.upper()}配置项不能为空")
        
        # 处理接收邮箱列表
        if config['recipient_emails']:
            config['recipient_emails'] = [email.strip() for email in config['recipient_emails'].split(',') if email.strip()]
    
    else:
        raise ValueError(f"不支持的NOTIFICATION_TYPE: {notification_type}。支持的类型: wechat, email")
    
    # 处理监控模型列表
    if config['monitored_models']:
        config['monitored_models'] = [model.strip() for model in config['monitored_models'].split(',') if model.strip()]
    else:
        config['monitored_models'] = None
    
    return config


def main():
    """主函数"""
    parser = argparse.ArgumentParser(description='AI交易监控系统')
    parser.add_argument('--test', action='store_true', help='测试通知功能')
    parser.add_argument('--log-level', default='INFO', choices=['DEBUG', 'INFO', 'WARNING', 'ERROR'],
                       help='日志级别')
    parser.add_argument('--config', help='配置文件路径')
    
    args = parser.parse_args()
    
    try:
        # 设置日志
        setup_logging(args.log_level)
        logger = logging.getLogger(__name__)
        
        logger.info("AI交易监控系统启动")
        
        # 加载配置
        if args.config:
            os.environ['DOTENV_PATH'] = args.config
        
        config = load_config()
        
        logger.info(f"配置加载完成:")
        logger.info(f"  API地址: {config['api_url']}")
        logger.info(f"  通知类型: {config['notification_type']}")
        logger.info(f"  监控模型: {config['monitored_models'] or '全部模型'}")
        logger.info(f"  日志级别: {config['log_level']}")
        logger.info(f"  保存历史数据: {config['save_history_data']}")
        logger.info(f"  代理配置: {'已启用' if config['enable_proxy'] else '未启用'}")
        if config['enable_proxy']:
            logger.info(f"  代理地址: {config['proxy_type']}://{config['proxy_host']}:{config['proxy_port']}")
        
        # 创建监控器（传递代理配置）
        common_params = {
            'api_url': config['api_url'],
            'monitored_models': config['monitored_models'],
            'save_history_data': config['save_history_data'],
            'enable_proxy': config['enable_proxy'],
            'proxy_type': config['proxy_type'],
            'proxy_host': config['proxy_host'],
            'proxy_port': config['proxy_port'],
            'proxy_username': config['proxy_username'],
            'proxy_password': config['proxy_password']
        }
        
        if config['notification_type'] == 'wechat':
            monitor = TradingMonitor(
                webhook_url=config['webhook_url'],
                **common_params
            )
        elif config['notification_type'] == 'email':
            monitor = TradingMonitor(
                smtp_host=config['smtp_host'],
                smtp_port=config['smtp_port'],
                smtp_use_tls=config['smtp_use_tls'],
                sender_email=config['sender_email'],
                sender_password=config['sender_password'],
                recipient_emails=config['recipient_emails'],
                **common_params
            )
        
        # 测试模式
        if args.test:
            logger.info("运行测试模式")
            if monitor.test_notification():
                logger.info("测试通知发送成功")
                print("✅ 测试通知发送成功！请检查企业微信群是否收到消息。")
            else:
                logger.error("测试通知发送失败")
                print("❌ 测试通知发送失败！请检查配置是否正确。")
            return
        
        # 启动监控
        logger.info("开始启动监控系统...")
        print("🚀 AI交易监控系统已启动")
        print("📊 系统将每分钟检查一次持仓变化")
        print("📱 如有交易变化将发送企业微信通知")
        print("⏹️  按 Ctrl+C 停止监控")
        
        monitor.start_monitoring()
        
    except KeyboardInterrupt:
        print("\n👋 监控系统已停止")
    except Exception as e:
        print(f"❌ 系统启动失败: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()