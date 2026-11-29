"""
网格组合专用指标测试

网格卡片展示的是网格策略真正关心的两项，与再平衡完全独立：
- 持仓收益率 = 当前总持仓市值 / 当前总持仓成本 − 1（浮动盈亏率）
- 累计盈利   = 已止盈资产盈利累计（已落袋的部分）
"""

import sys
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from src.strategy.ledger.stats import compute_pool_stats
from src.strategy.ledger.trade import CashFlowType, Trade, TradeId, TradeSide


def make_trade(trade_id, on_date, side, code, shares, price,
               action=None, pool=CashFlowType.GRID):
    """构造一笔流水"""
    return Trade(
        id=TradeId(trade_id),
        on_date=on_date,
        side=side,
        pool=pool,
        asset_code=code,
        shares=Decimal(str(shares)),
        price=Decimal(str(price)),
        amount=Decimal(str(shares)) * Decimal(str(price)),
        action=action,
    )


class TestPositionReturn(unittest.TestCase):
    """持仓收益率 = 持仓市值 / 持仓成本 − 1"""

    def test_position_return_formula(self):
        """市值 / 成本 的比率"""
        trades = [
            make_trade("2026-01-05-buy-001", date(2026, 1, 5),
                       TradeSide.BUY, "515180", 1000, 10),
        ]
        prices = {"515180": Decimal("12")}

        stats = compute_pool_stats(
            CashFlowType.GRID, trades, prices, Decimal("200000"))

        # 成本 10000，市值 12000 -> 收益率 = 12000/10000 − 1 = +20%
        self.assertEqual(stats.position_cost, Decimal("10000"))
        self.assertEqual(stats.market_value, Decimal("12000"))
        self.assertAlmostEqual(float(stats.position_return), 0.2, places=10)

    def test_position_return_uses_current_holdings_only(self):
        """卖出部分不计入持仓成本（成本按均价比例释放）"""
        trades = [
            make_trade("2026-01-05-buy-001", date(2026, 1, 5),
                       TradeSide.BUY, "515180", 1000, 10),
            make_trade("2026-01-06-sell-001", date(2026, 1, 6),
                       TradeSide.SELL, "515180", 500, 12, action="take_profit"),
        ]
        prices = {"515180": Decimal("12")}

        stats = compute_pool_stats(
            CashFlowType.GRID, trades, prices, Decimal("200000"))

        # 卖出 500 份（均价 10）释放成本 5000，剩成本 5000
        self.assertEqual(stats.position_cost, Decimal("5000"))
        # 剩 500 份 × 12 = 6000
        self.assertEqual(stats.market_value, Decimal("6000"))
        self.assertAlmostEqual(float(stats.position_return), 0.2, places=10)

    def test_position_return_zero_when_no_position(self):
        """无持仓时收益率为 0（不报错）"""
        stats = compute_pool_stats(
            CashFlowType.GRID, [], {}, Decimal("200000"))
        self.assertEqual(stats.position_cost, Decimal("0"))
        self.assertEqual(stats.position_return, Decimal("0"))


class TestRealizedProfit(unittest.TestCase):
    """累计盈利 = 已止盈资产盈利累计"""

    def test_take_profit_profit_counted(self):
        """止盈卖出的盈利计入累计盈利"""
        trades = [
            make_trade("2026-01-05-buy-001", date(2026, 1, 5),
                       TradeSide.BUY, "515180", 1000, 10),
            make_trade("2026-01-10-sell-001", date(2026, 1, 10),
                       TradeSide.SELL, "515180", 1000, 12, action="take_profit"),
        ]
        prices = {"515180": Decimal("12")}

        stats = compute_pool_stats(
            CashFlowType.GRID, trades, prices, Decimal("200000"))

        # 卖出 12000 - 成本 10000 = 盈利 2000
        self.assertEqual(stats.realized_profit, Decimal("2000"))
        # 持仓已清空
        self.assertEqual(stats.market_value, Decimal("0"))

    def test_reduce_sell_not_counted_as_take_profit(self):
        """减仓卖出不计入「已止盈盈利」（只有止盈算落袋）"""
        trades = [
            make_trade("2026-01-05-buy-001", date(2026, 1, 5),
                       TradeSide.BUY, "515180", 1000, 10),
            make_trade("2026-01-10-sell-001", date(2026, 1, 10),
                       TradeSide.SELL, "515180", 500, 12, action="reduce"),
        ]
        prices = {"515180": Decimal("12")}

        stats = compute_pool_stats(
            CashFlowType.GRID, trades, prices, Decimal("200000"))

        # 减仓不计入已止盈盈利
        self.assertEqual(stats.realized_profit, Decimal("0"))
        # 但浮动盈亏体现在持仓收益率里
        # 剩 500 份，成本 5000，市值 6000 -> 6000/5000 − 1 = +20%
        self.assertAlmostEqual(float(stats.position_return), 0.2, places=10)

    def test_multiple_take_profits_accumulate(self):
        """多轮止盈的盈利累计"""
        trades = [
            # 第一轮
            make_trade("2026-01-05-buy-001", date(2026, 1, 5),
                       TradeSide.BUY, "515180", 1000, 10),
            make_trade("2026-01-10-sell-001", date(2026, 1, 10),
                       TradeSide.SELL, "515180", 1000, 11, action="take_profit"),
            # 第二轮
            make_trade("2026-02-05-buy-001", date(2026, 2, 5),
                       TradeSide.BUY, "515180", 1000, 10),
            make_trade("2026-02-10-sell-001", date(2026, 2, 10),
                       TradeSide.SELL, "515180", 1000, 12, action="take_profit"),
        ]
        prices = {"515180": Decimal("12")}

        stats = compute_pool_stats(
            CashFlowType.GRID, trades, prices, Decimal("200000"))

        # 第一轮 +1000，第二轮 +2000 -> 累计 3000
        self.assertEqual(stats.realized_profit, Decimal("3000"))

    def test_grid_pool_is_independent_from_rebalance(self):
        """网格池的指标只算网格自己的流水，与再平衡独立"""
        grid_trades = [
            make_trade("2026-01-05-buy-001", date(2026, 1, 5),
                       TradeSide.BUY, "515180", 1000, 10),
            make_trade("2026-01-10-sell-001", date(2026, 1, 10),
                       TradeSide.SELL, "515180", 1000, 12, action="take_profit"),
        ]
        rebalance_trades = [
            make_trade("2026-01-06-buy-001", date(2026, 1, 6),
                       TradeSide.BUY, "159937", 500, 7,
                       pool=CashFlowType.REAL),
        ]
        prices = {"515180": Decimal("12"), "159937": Decimal("7")}

        grid_stats = compute_pool_stats(
            CashFlowType.GRID, grid_trades, prices, Decimal("200000"))
        reb_stats = compute_pool_stats(
            CashFlowType.REAL, rebalance_trades, prices, Decimal("200000"))

        # 网格：止盈盈利 2000，持仓已清空
        self.assertEqual(grid_stats.realized_profit, Decimal("2000"))
        self.assertEqual(grid_stats.market_value, Decimal("0"))
        # 再平衡：与网格互不影响
        self.assertEqual(reb_stats.realized_profit, Decimal("0"))
        self.assertEqual(reb_stats.market_value, Decimal("3500"))


class TestFrontendGridStats(unittest.TestCase):
    """前端展示层"""

    def test_grid_card_hides_budget_cash_total(self):
        """网格卡片不展示 网格预算 / 现金余额 / 总资产"""
        app_js = (ROOT / "app.js").read_text(encoding="utf-8")
        self.assertIn("gridStatPairs", app_js,
                      "app.js 应有网格专用的展示项函数")
        # 网格专用函数里不含被删的三项
        start = app_js.index("function gridStatPairs")
        body = app_js[start:app_js.index("\n}", start)]
        for label in ("网格预算", "现金余额", "总资产"):
            self.assertNotIn(label, body,
                             f"网格卡片不应展示 {label}")

    def test_grid_card_shows_new_metrics(self):
        """网格卡片展示 持仓收益率 / 累计盈利"""
        app_js = (ROOT / "app.js").read_text(encoding="utf-8")
        start = app_js.index("function gridStatPairs")
        body = app_js[start:app_js.index("\n}", start)]
        self.assertIn("持仓收益率", body)
        self.assertIn("累计盈利", body)
        self.assertIn("position_return", body)
        self.assertIn("realized_profit", body)


if __name__ == '__main__':
    unittest.main()
