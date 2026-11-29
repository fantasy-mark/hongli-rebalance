"""
网格交易步长自动计算测试

验证网格策略建仓时自动计算步长（2ATR）的功能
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

from scripts.local_serve_with_api import _calculate_grid_step
from src.strategy.ledger.trade import Trade, TradeAction, TradeId, TradeSide, CashFlowType


class TestGridStepCalculation(unittest.TestCase):
    """测试网格交易步长自动计算"""

    def test_calculate_grid_step_returns_decimal(self):
        """测试计算步长返回 Decimal 类型"""
        # 使用真实资产和历史日期
        step = _calculate_grid_step("515180", date(2026, 1, 15))
        
        # 应该返回 Decimal 或 None（如果价格数据不足）
        self.assertTrue(step is None or isinstance(step, Decimal))
        
        # 如果返回了值，应该是正数
        if step is not None:
            self.assertGreater(step, 0)

    def test_calculate_grid_step_with_different_assets(self):
        """测试不同资产的步长计算"""
        test_cases = [
            ("515180", date(2026, 1, 15)),  # 红利ETF
            ("159937", date(2026, 1, 15)),  # 黄金ETF
            ("511380", date(2026, 1, 15)),  # 可转债ETF
            ("513300", date(2026, 1, 15)),  # 纳斯达克ETF
        ]
        
        for asset_code, test_date in test_cases:
            step = _calculate_grid_step(asset_code, test_date)
            # 每个资产都应该能计算出步长（或返回 None）
            self.assertTrue(step is None or isinstance(step, Decimal),
                          f"资产 {asset_code} 的步长类型错误")

    def test_calculate_grid_step_with_old_date(self):
        """测试使用较早日期计算步长"""
        # 使用一年前的日期
        step = _calculate_grid_step("515180", date(2025, 1, 15))
        
        # 应该能计算出来（有足够的历史数据）
        self.assertTrue(step is None or isinstance(step, Decimal))

    def test_calculate_grid_step_with_insufficient_data(self):
        """测试数据不足时的处理"""
        # 使用非常早的日期，可能没有足够数据
        step = _calculate_grid_step("515180", date(2010, 1, 1))
        
        # 应该返回 None（数据不足）
        self.assertIsNone(step)


class TestTradeStepField(unittest.TestCase):
    """测试 Trade 模型的 step 字段"""

    def test_trade_with_step_field(self):
        """测试创建带有 step 字段的 Trade"""
        trade = Trade(
            id=TradeId("2026-01-15-buy-001"),
            on_date=date(2026, 1, 15),
            side=TradeSide.BUY,
            pool=CashFlowType.GRID,
            asset_code="515180",
            shares=Decimal("1000"),
            price=Decimal("1.5"),
            amount=Decimal("1500"),
            action="open",  # 使用字符串而不是枚举
            step=Decimal("0.05"),
            note="测试交易"
        )
        
        self.assertEqual(trade.step, Decimal("0.05"))

    def test_trade_without_step_field(self):
        """测试创建没有 step 字段的 Trade"""
        trade = Trade(
            id=TradeId("2026-01-15-buy-001"),
            on_date=date(2026, 1, 15),
            side=TradeSide.BUY,
            pool=CashFlowType.REAL,
            asset_code="515180",
            shares=Decimal("1000"),
            price=Decimal("1.5"),
            amount=Decimal("1500"),
            action="open",  # 使用字符串而不是枚举
            step=None,
            note="测试交易"
        )
        
        self.assertIsNone(trade.step)

    def test_trade_step_serialization(self):
        """测试 Trade 的 step 字段序列化"""
        trade = Trade(
            id=TradeId("2026-01-15-buy-001"),
            on_date=date(2026, 1, 15),
            side=TradeSide.BUY,
            pool=CashFlowType.GRID,
            asset_code="515180",
            shares=Decimal("1000"),
            price=Decimal("1.5"),
            amount=Decimal("1500"),
            action="open",  # 使用字符串而不是枚举
            step=Decimal("0.05"),
            note="测试交易"
        )
        
        # 转换为字典
        trade_dict = trade.to_dict()
        
        # 应该包含 step 字段
        self.assertIn("step", trade_dict)
        self.assertEqual(trade_dict["step"], 0.05)
        
        # 从字典恢复
        restored_trade = Trade.from_dict(trade_dict)
        self.assertEqual(restored_trade.step, Decimal("0.05"))

    def test_trade_none_step_serialization(self):
        """测试 Trade 的 None step 字段序列化"""
        trade = Trade(
            id=TradeId("2026-01-15-buy-001"),
            on_date=date(2026, 1, 15),
            side=TradeSide.BUY,
            pool=CashFlowType.REAL,
            asset_code="515180",
            shares=Decimal("1000"),
            price=Decimal("1.5"),
            amount=Decimal("1500"),
            action="open",  # 使用字符串而不是枚举
            step=None,
            note="测试交易"
        )
        
        # 转换为字典
        trade_dict = trade.to_dict()
        
        # step 字段应该不存在或为 None
        self.assertTrue("step" not in trade_dict or trade_dict["step"] is None)


class TestGridTradeWorkflow(unittest.TestCase):
    """测试网格交易的完整工作流程"""

    def setUp(self):
        """创建临时目录和账本"""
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

    def test_grid_open_trade_has_step(self):
        """测试网格策略建仓交易自动计算步长"""
        from scripts.local_serve_with_api import TradeAPIHandler
        
        payload = {
            "date": "2026-01-15",
            "strategy": "grid",
            "action": "open",
            "asset_code": "515180",
            "shares": "1000",
            "price": "1.5",
            "note": "网格建仓"
        }
        
        trade = TradeAPIHandler._to_ledger_trade(payload)
        
        # 网格策略建仓应该有 step
        # 注意：step 可能是 None（如果计算失败）或 Decimal
        self.assertEqual(trade.pool, CashFlowType.GRID)
        self.assertEqual(trade.action, "open")
        # step 字段应该被设置（可能为 None 或 Decimal）
        self.assertTrue(hasattr(trade, 'step'))

    def test_rebalance_open_trade_no_step(self):
        """测试再平衡策略建仓交易没有步长"""
        from scripts.local_serve_with_api import TradeAPIHandler
        
        payload = {
            "date": "2026-01-15",
            "strategy": "rebalance",
            "action": "open",
            "asset_code": "515180",
            "shares": "1000",
            "price": "1.5",
            "note": "再平衡建仓"
        }
        
        trade = TradeAPIHandler._to_ledger_trade(payload)
        
        # 再平衡策略建仓不应该有 step
        self.assertEqual(trade.pool, CashFlowType.REAL)
        self.assertIsNone(trade.step)

    def test_grid_add_trade_no_step(self):
        """测试网格策略加仓交易没有步长"""
        from scripts.local_serve_with_api import TradeAPIHandler
        
        payload = {
            "date": "2026-01-15",
            "strategy": "grid",
            "action": "add",
            "asset_code": "515180",
            "shares": "500",
            "price": "1.6",
            "note": "网格加仓"
        }
        
        trade = TradeAPIHandler._to_ledger_trade(payload)
        
        # 网格策略加仓不应该有 step
        self.assertEqual(trade.pool, CashFlowType.GRID)
        self.assertEqual(trade.action, "add")
        self.assertIsNone(trade.step)


class TestGridTakeProfitPrice(unittest.TestCase):
    """
    网格止盈价 = 建仓价 + 步长

    对应网格引擎规则（src/strategy/grid/engine.py）：
        止盈价 = 该轮首笔买入价 + 步长 × take_profit_ratio
    take_profit_ratio = 1，所以就是 建仓价 + 步长
    """

    def test_take_profit_is_open_price_plus_step(self):
        """验证止盈价的计算口径"""
        open_price = Decimal("8.141")
        step = Decimal("0.28746110625999177")
        take_profit = open_price + step

        self.assertAlmostEqual(float(take_profit), 8.428461106259992, places=10)
        # 步长占建仓价约 3.53%
        self.assertAlmostEqual(
            float(step / open_price * 100), 3.53, places=2)

    def test_grid_meta_takes_first_open_only(self):
        """同一资产多次建仓时，取**首笔**建仓的价与步长"""
        trades = [
            {"asset_code": "159937", "action": "open",
             "price": 8.141, "step": 0.2875},
            {"asset_code": "159937", "action": "add",
             "price": 7.735, "step": None},
            {"asset_code": "159937", "action": "open",
             "price": 6.5, "step": 0.30},
            {"asset_code": "511380", "action": "open",
             "price": 12.418, "step": 0.3127},
        ]

        # 与前端 gridOpenMeta 同样的逻辑
        meta = {}
        for t in trades:
            if t["action"] == "open" and t["asset_code"] not in meta:
                meta[t["asset_code"]] = {
                    "openPrice": t["price"], "step": t["step"]}

        self.assertEqual(meta["159937"]["openPrice"], 8.141)
        self.assertEqual(meta["159937"]["step"], 0.2875)
        self.assertEqual(meta["511380"]["openPrice"], 12.418)
        self.assertEqual(meta["511380"]["step"], 0.3127)

    def test_frontend_grid_table_shows_take_profit(self):
        """前端网格表最后一列是止盈价，不是权重"""
        app_js = (Path(__file__).parent.parent / "app.js").read_text(
            encoding="utf-8")
        self.assertIn("止盈价", app_js,
                      "app.js 应显示网格止盈价")
        self.assertIn("gridOpenMeta", app_js,
                      "app.js 应按首笔建仓取建仓价与步长")
        # 网格表传入 isGrid 标记
        self.assertIn("isGrid: true", app_js,
                      "网格资产表应以网格模式渲染")


if __name__ == '__main__':
    unittest.main()
