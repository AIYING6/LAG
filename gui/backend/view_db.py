"""查看数据库内容的工具脚本"""
import sqlite3
import sys

def get_column_widths(columns, rows, max_width=40):
    """计算每列的最佳宽度"""
    widths = [len(str(col)) for col in columns]
    for row in rows:
        for i, val in enumerate(row):
            val_str = str(val) if val is not None else "NULL"
            if len(val_str) > max_width:
                val_str = val_str[:max_width-3] + "..."
            widths[i] = max(widths[i], len(val_str))
    return [min(w, max_width) for w in widths]

def format_value(val, width):
    """格式化单个值"""
    if val is None:
        val_str = "NULL"
    else:
        val_str = str(val)
    if len(val_str) > width:
        val_str = val_str[:width-3] + "..."
    return val_str.ljust(width)

def print_table(cursor, table_name):
    """打印单个表的内容"""
    # 获取表结构
    cursor.execute(f"PRAGMA table_info({table_name})")
    columns_info = cursor.fetchall()
    columns = [col[1] for col in columns_info]
    
    # 获取数据
    cursor.execute(f"SELECT * FROM {table_name}")
    rows = cursor.fetchall()
    
    print("\n" + "=" * 80)
    print(f"📋 表: {table_name} (共 {len(rows)} 条记录)")
    print("=" * 80)
    
    if not rows:
        print("  (空表)")
        return
    
    # 计算列宽
    widths = get_column_widths(columns, rows)
    
    # 打印表头
    header = " | ".join(format_value(col, widths[i]) for i, col in enumerate(columns))
    print(header)
    print("-" * len(header))
    
    # 打印数据行
    for row in rows:
        row_str = " | ".join(format_value(val, widths[i]) for i, val in enumerate(row))
        print(row_str)

def view_all_tables(db_path='cac.db'):
    """查看所有表的数据"""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # 获取所有表
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    tables = [row[0] for row in cursor.fetchall()]
    
    print("\n" + "🗄️ " + "=" * 76)
    print(f"   数据库: {db_path}")
    print(f"   共 {len(tables)} 个表: {', '.join(tables)}")
    print("=" * 80)
    
    # 打印每个表
    for table in tables:
        print_table(cursor, table)
    
    # 统计摘要
    print("\n" + "=" * 80)
    print("📊 数据统计摘要")
    print("=" * 80)
    for table in tables:
        cursor.execute(f"SELECT COUNT(*) FROM {table}")
        count = cursor.fetchone()[0]
        print(f"  {table}: {count} 条记录")
    
    conn.close()

def view_single_table(table_name, db_path='cac.db'):
    """查看单个表的数据"""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # 检查表是否存在
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table_name,))
    if not cursor.fetchone():
        print(f"❌ 表 '{table_name}' 不存在")
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        tables = [row[0] for row in cursor.fetchall()]
        print(f"可用的表: {', '.join(tables)}")
        conn.close()
        return
    
    print_table(cursor, table_name)
    conn.close()

def show_help():
    """显示帮助信息"""
    print("""
数据库查看工具
==============

用法:
  python view_db.py              # 查看所有表的数据
  python view_db.py <表名>       # 查看指定表的数据
  python view_db.py --help       # 显示帮助

示例:
  python view_db.py users        # 查看用户表
  python view_db.py scenarios    # 查看场景表
  python view_db.py training_tasks  # 查看训练任务表
""")

if __name__ == "__main__":
    if len(sys.argv) == 1:
        # 无参数：查看所有表
        view_all_tables()
    elif sys.argv[1] in ['--help', '-h', 'help']:
        show_help()
    else:
        # 指定表名
        view_single_table(sys.argv[1])
