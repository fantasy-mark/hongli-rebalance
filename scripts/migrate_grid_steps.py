"""
网格交易步长迁移脚本

为现有的网格建仓交易计算并填充步长值（2ATR）
"""

import sys
import json
from pathlib import Path
from datetime import date
from decimal import Decimal

# 配置控制台编码
sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.strategy.ledger.store import JsonFileTradeLedgerRepository
from src.data.service import PriceQueryService
from src.data.indicators import PriceCalculator
from src.data.models import AssetCode, AdjustedPriceSeries


def calculate_grid_step(asset_code: str, on_date: date) -> Decimal | None:
    """
    计算网格交易的步长（建仓日的2ATR）
    
    Args:
        asset_code: 资产代码
        on_date: 建仓日期
    
    Returns:
        步长值（2ATR），计算失败时返回 None
    """
    try:
        service = PriceQueryService()
        # 获取截止到建仓日的价格数据
        prices_df = service.get_adjusted_prices(
            asset_code, 
            start_date=None,
            end_date=on_date.isoformat()
        )
        
        if prices_df.empty:
            return None
        
        # 将DataFrame转换为AdjustedPriceSeries
        asset_code_obj = AssetCode.from_string(asset_code)
        series = AdjustedPriceSeries.from_dataframe(asset_code_obj, prices_df)
        
        # 计算ATR（周期120）
        atr_period = 120
        atr = PriceCalculator.calculate_atr(series, period=atr_period, index=-1)
        
        if atr <= 0:
            return None
        
        # 步长 = 2ATR
        step = atr * Decimal("2")
        return step
        
    except Exception as e:
        print(f"警告: 计算 {asset_code} 在 {on_date} 的步长失败: {e}")
        return None


def migrate_grid_steps():
    """为现有的网格建仓交易计算并填充步长值"""
    print("开始迁移网格交易步长...")
    
    # 加载账本
    ledger_dir = Path(__file__).parent.parent / "data"
    repo = JsonFileTradeLedgerRepository(str(ledger_dir))
    ledger = repo.load()
    
    # 统计信息
    total_grid_open = 0
    updated_count = 0
    failed_count = 0
    
    # 遍历所有交易
    for trade in ledger.trades:
        # 只处理网格策略的建仓交易
        if trade.pool.value == "grid" and trade.action == "open":
            total_grid_open += 1
            
            # 如果已经有步长值，跳过
            if trade.step is not None:
                print(f"  跳过 {trade.id}: 已有步长值 {trade.step}")
                continue
            
            # 计算步长
            print(f"  计算 {trade.id} ({trade.asset_code} @ {trade.on_date})...")
            step = calculate_grid_step(trade.asset_code, trade.on_date)
            
            if step is not None:
                # 更新交易记录
                updated_trade = trade.__class__(
                    id=trade.id,
                    on_date=trade.on_date,
                    side=trade.side,
                    pool=trade.pool,
                    asset_code=trade.asset_code,
                    shares=trade.shares,
                    price=trade.price,
                    amount=trade.amount,
                    action=trade.action,
                    step=step,
                    fee=trade.fee,
                    note=trade.note
                )
                
                # 替换原交易
                idx = ledger.trades.index(trade)
                ledger.trades[idx] = updated_trade
                
                updated_count += 1
                print(f"    ✓ 步长: {step:.4f}")
            else:
                failed_count += 1
                print(f"    ✗ 计算失败")
    
    # 保存更新后的账本
    if updated_count > 0:
        repo.save(ledger)
        print(f"\n迁移完成:")
        print(f"  总计网格建仓交易: {total_grid_open}")
        print(f"  成功更新: {updated_count}")
        print(f"  计算失败: {failed_count}")
        print(f"\n账本已保存")
    else:
        print(f"\n无需更新")
        print(f"  总计网格建仓交易: {total_grid_open}")
        print(f"  已有步长值: {total_grid_open - failed_count}")
        print(f"  计算失败: {failed_count}")


if __name__ == "__main__":
    migrate_grid_steps()
