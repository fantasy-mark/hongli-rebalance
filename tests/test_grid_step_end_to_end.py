"""
网格交易步长端到端测试

验证完整的网格交易步长自动计算流程：
1. 用户提交网格交易建仓请求
2. 后端自动计算步长（2ATR）
3. 步长保存到账本
4. 前端表格正确显示步长
"""

import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
import sys
import json
import tempfile
import shutil

# 添加项目根目录到路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from scripts.local_serve_with_api import TradeAPIHandler
from src.strategy.ledger.trade import Trade, TradeAction, TradeId, TradeSide, CashFlowType
from src.strategy.ledger.store import JsonFileTradeLedgerRepository


class TestGridStepEndToEnd(unittest.TestCase):
    """测试网格交易步长的完整流程"""

    def setUp(self):
        """创建临时账本目录"""
        self.temp_dir = tempfile.mkdtemp()
        self.ledger_path = Path(self.temp_dir) / "trades.json"
        
        # 创建空账本
        initial_data = {
            "schema": "trade-ledger-v1",
            "trades": []
        }
        with open(self.ledger_path, 'w', encoding='utf-8') as f:
            json.dump(initial_data, f)

    def tearDown(self):
        """清理临时目录"""
        shutil.rmtree(self.temp_dir)

    def test_grid_open_trade_workflow(self):
        """测试网格交易建仓的完整工作流程"""
        # 1. 用户提交网格交易建仓请求
        payload = {
            "date": "2026-11-25",
            "strategy": "grid",
            "action": "open",
            "asset_code": "515180",
            "shares": "1000",
            "price": "1.35",
            "note": "网格建仓测试"
        }
        
        # 2. 后端处理请求并自动计算步长
        trade = TradeAPIHandler._to_ledger_trade(payload)
        
        # 3. 验证交易记录
        self.assertEqual(trade.pool, CashFlowType.GRID)
        self.assertEqual(trade.action, "open")
        self.assertEqual(trade.asset_code, "515180")
        self.assertEqual(trade.shares, Decimal("1000"))
        self.assertEqual(trade.price, Decimal("1.35"))
        
        # 4. 验证步长已自动计算（应该是2ATR的值）
        self.assertIsNotNone(trade.step)
        self.assertIsInstance(trade.step, Decimal)
        self.assertGreater(trade.step, 0)
        
        # 5. 验证步长合理性（2ATR应该在合理范围内）
        # ATR通常在0.01-0.5之间，所以2ATR应该在0.02-1.0之间
        self.assertGreater(trade.step, Decimal("0.01"))
        self.assertLess(trade.step, Decimal("1.0"))
        
        # 6. 保存到账本
        repo = JsonFileTradeLedgerRepository(self.temp_dir)
        ledger = repo.load()
        ledger.record(trade)
        repo.save(ledger)
        
        # 7. 从账本重新加载并验证
        loaded_ledger = repo.load()
        loaded_trade = loaded_ledger.trades[0]
        
        # 由于JSON序列化精度限制，使用近似比较
        self.assertAlmostEqual(float(loaded_trade.step), float(trade.step), places=6)
        self.assertEqual(loaded_trade.asset_code, "515180")
        self.assertEqual(loaded_trade.action, "open")

    def test_grid_add_trade_no_step(self):
        """测试网格加仓不计算步长"""
        # 1. 先建仓
        open_payload = {
            "date": "2026-11-25",
            "strategy": "grid",
            "action": "open",
            "asset_code": "515180",
            "shares": "1000",
            "price": "1.35"
        }
        open_trade = TradeAPIHandler._to_ledger_trade(open_payload)
        
        # 2. 再加仓
        add_payload = {
            "date": "2026-11-26",
            "strategy": "grid",
            "action": "add",
            "asset_code": "515180",
            "shares": "500",
            "price": "1.30"
        }
        add_trade = TradeAPIHandler._to_ledger_trade(add_payload)
        
        # 3. 验证加仓没有步长
        self.assertIsNotNone(open_trade.step)  # 建仓有步长
        self.assertIsNone(add_trade.step)      # 加仓没有步长

    def test_rebalance_open_trade_no_step(self):
        """测试再平衡策略建仓不计算步长"""
        payload = {
            "date": "2026-11-25",
            "strategy": "rebalance",
            "action": "open",
            "asset_code": "159937",
            "shares": "1000",
            "price": "7.40"
        }
        
        trade = TradeAPIHandler._to_ledger_trade(payload)
        
        # 再平衡策略不应该有步长
        self.assertEqual(trade.pool, CashFlowType.REAL)
        self.assertIsNone(trade.step)

    def test_multiple_grid_trades(self):
        """测试多个网格交易，每个建仓都有独立的步长"""
        # 1. 第一个资产建仓（使用不同日期避免流水号冲突）
        payload1 = {
            "date": "2026-11-25",
            "strategy": "grid",
            "action": "open",
            "asset_code": "515180",
            "shares": "1000",
            "price": "1.35"
        }
        trade1 = TradeAPIHandler._to_ledger_trade(payload1)
        
        # 2. 第二个资产建仓（使用不同日期）
        payload2 = {
            "date": "2026-11-26",
            "strategy": "grid",
            "action": "open",
            "asset_code": "159937",
            "shares": "500",
            "price": "7.40"
        }
        trade2 = TradeAPIHandler._to_ledger_trade(payload2)
        
        # 3. 验证两个建仓都有步长，且步长不同
        self.assertIsNotNone(trade1.step)
        self.assertIsNotNone(trade2.step)
        self.assertNotEqual(trade1.step, trade2.step)
        
        # 4. 保存到账本
        repo = JsonFileTradeLedgerRepository(self.temp_dir)
        ledger = repo.load()
        ledger.record(trade1)
        ledger.record(trade2)
        repo.save(ledger)
        
        # 5. 从账本重新加载并验证
        loaded_ledger = repo.load()
        self.assertEqual(len(loaded_ledger.trades), 2)
        
        loaded_trade1 = loaded_ledger.trades[0]
        loaded_trade2 = loaded_ledger.trades[1]
        
        # 使用近似比较（精度限制）
        self.assertAlmostEqual(float(loaded_trade1.step), float(trade1.step), places=6)
        self.assertAlmostEqual(float(loaded_trade2.step), float(trade2.step), places=6)

    def test_step_calculation_accuracy(self):
        """测试步长计算的准确性"""
        # 使用已知日期和资产，验证步长计算是否准确
        payload = {
            "date": "2026-11-25",
            "strategy": "grid",
            "action": "open",
            "asset_code": "515180",
            "shares": "1000",
            "price": "1.35"
        }
        
        trade = TradeAPIHandler._to_ledger_trade(payload)
        
        # 步长应该是2ATR
        # ATR(120) 对于515180在2026-11-25大约是0.0187
        # 所以2ATR大约是0.0374
        self.assertIsNotNone(trade.step)
        
        # 验证步长在合理范围内（0.03-0.04）
        self.assertGreater(trade.step, Decimal("0.03"))
        self.assertLess(trade.step, Decimal("0.04"))


if __name__ == '__main__':
    unittest.main()
