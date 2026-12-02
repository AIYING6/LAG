"""
数据库初始化
"""
from loguru import logger
from sqlalchemy import inspect

from database.base import Base
from database.session import engine
from app.core.config import settings


def init_database():
    """初始化数据库，创建所有表"""
    # 延迟导入所有模型以确保它们被注册到 Base.metadata
    from app.models.user import User
    from app.models.training import TrainingTask, TrainingEpisode, TrainingConfig, Checkpoint
    from app.models.scenario import Scenario
    from app.models.aircraft import AircraftModel, MissileModel, RadarModel
    from app.models.tactic import CustomTactic
    from app.models.tactic_stats import TacticStat
    from app.models.permission import Permission, RolePermission, UserPermission, ResourceAssignment  # noqa: F401
    from app.models.cluster_record import ClusterTaskRecord, ClusterTaskLog  # noqa: F401
    from app.models.audit import AuditLog  # noqa: F401
    from app.models.system_data import DataAsset, DataJob, SystemLogSetting  # noqa: F401
    
    logger.info("正在初始化数据库...")
    
    # 检查并创建表
    inspector = inspect(engine)
    existing_tables = inspector.get_table_names()
    
    # 获取所有定义的表名
    defined_tables = Base.metadata.tables.keys()
    
    # 找出需要创建的表
    tables_to_create = set(defined_tables) - set(existing_tables)
    
    if tables_to_create:
        logger.info(f"创建新表: {tables_to_create}")
        Base.metadata.create_all(bind=engine)
    else:
        logger.info("所有表已存在")

    # 确保新增列存在（后向兼容 —— 对已有的表追加列）
    _ensure_columns(inspector)

    # 运行数据库迁移（后向兼容）
    if settings.AUTO_MIGRATE:
        from database.migrations import upgrade_head
        upgrade_head()
    
    # 创建默认数据
    _create_default_data()
    
    logger.info("数据库初始化完成")


def _ensure_columns(inspector):
    """确保新增的列存在于已有表中（后向兼容）。"""
    _add_column_if_missing(
        inspector, engine,
        table="custom_tactics",
        column="deployed",
        column_def="BOOLEAN DEFAULT 0",
    )
    _add_column_if_missing(
        inspector, engine,
        table="tactic_stats",
        column="elo_rating",
        column_def="FLOAT DEFAULT 1000.0",
    )
    _add_column_if_missing(
        inspector, engine,
        table="cluster_task_records",
        column="avoidance_path_algorithm",
        column_def="VARCHAR(50)",
    )
    _add_column_if_missing(
        inspector, engine,
        table="cluster_task_records",
        column="strike_tracking_algorithm",
        column_def="VARCHAR(50)",
    )


def _add_column_if_missing(inspector, engine_obj, table: str, column: str, column_def: str):
    """如果表存在但缺少列，则添加该列。"""
    if table not in inspector.get_table_names():
        return
    existing_cols = {col['name'] for col in inspector.get_columns(table)}
    if column not in existing_cols:
        from sqlalchemy import text
        with engine_obj.begin() as conn:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {column_def}"))
        logger.info(f"Added column '{column}' to table '{table}'")


def _create_default_data():
    """创建默认数据"""
    from database.session import SessionLocal
    from app.core.security import get_password_hash
    from app.models.user import User
    
    db = SessionLocal()
    try:
        admin = None

        # 检查是否需要创建默认管理员用户
        if settings.CREATE_DEFAULT_ADMIN:
            admin_username = settings.DEFAULT_ADMIN_USERNAME or "admin"
            admin = db.query(User).filter(User.username == admin_username).first()

            if not admin:
                logger.info("创建默认管理员用户...")

                admin_password = settings.DEFAULT_ADMIN_PASSWORD
                if not admin_password:
                    if settings.DEBUG:
                        admin_password = "admin123"
                    else:
                        import secrets
                        admin_password = secrets.token_urlsafe(12)

                admin = User(
                    username=admin_username,
                    email=settings.DEFAULT_ADMIN_EMAIL,
                    hashed_password=get_password_hash(admin_password),
                    role="admin",
                    is_active=True,
                )
                db.add(admin)
                db.commit()

                if settings.DEBUG:
                    logger.info(f"默认管理员已创建 (用户名: {admin_username}, 密码: {admin_password})")
                else:
                    logger.warning(
                        "默认管理员已创建 (用户名: {})。首次密码: {}。请立即登录后修改密码，并在生产环境配置 SECRET_KEY/DEFAULT_ADMIN_PASSWORD。",
                        admin_username,
                        admin_password,
                    )
        
        # 权限字典与角色默认权限
        from app.services.permission_seed import seed_permissions
        seed_permissions(db)

        # 扫描既有集群模板登记为数据资产（幂等）
        try:
            from app.services.data_asset_service import data_asset_service
            admin_for_scan = admin or db.query(User).filter(User.role == "admin").first()
            if admin_for_scan is not None:
                scanned = data_asset_service.scan_cluster_templates(db, admin_for_scan.id)
                if scanned:
                    logger.info(f"已登记集群模板资产: {scanned}")
        except Exception as scan_exc:
            logger.warning(f"扫描集群模板资产失败（可忽略）: {scan_exc}")

        # 创建默认飞机配置
        _create_default_aircraft(db)
        
        # 创建默认场景
        _create_default_scenarios(db)
        
    except Exception as e:
        logger.error(f"创建默认数据失败: {e}")
        db.rollback()
    finally:
        db.close()


def _create_default_aircraft(db):
    """创建默认飞机配置"""
    from app.models.aircraft import AircraftModel, MissileModel
    
    default_aircraft = [
        {
            "name": "fixed_wing",
            "display_name": "翼龙-1",
            "aircraft_type": "fixed_wing",
            "generation": "standard",
            "jsbsim_model": "f16",
            "max_speed": 544,
            "max_altitude": 15240,
            "max_g": 9.0,
            "max_turn_rate": 18.0,
            "max_missiles": 6,
            "radar_range": 150,
            "description": "翼龙-1 固定翼作战平台",
        },
        {
            "name": "rotary_wing",
            "display_name": "彩虹-811",
            "aircraft_type": "rotary_wing",
            "generation": "standard",
            "jsbsim_model": "ah1s",
            "max_speed": 80,
            "max_altitude": 6400,
            "max_g": 3.5,
            "max_turn_rate": 10.0,
            "max_missiles": 4,
            "radar_range": 80,
            "description": "彩虹-811 旋翼作战平台",
        },
    ]
    
    for aircraft_data in default_aircraft:
        existing = db.query(AircraftModel).filter(AircraftModel.name == aircraft_data["name"]).first()
        if not existing:
            aircraft = AircraftModel(**aircraft_data)
            db.add(aircraft)
    
    # 创建默认导弹
    default_missiles = [
        {
            "name": "aim120",
            "display_name": "AIM-120 AMRAAM",
            "missile_type": "aam",
            "guidance": "active",
            "max_speed": 1360,  # m/s (Mach 4)
            "max_range": 120,  # km
            "min_range": 2,
            "max_g": 40.0,
            "seeker_fov": 60,
            "seeker_range": 20,
            "kill_radius": 8,
            "description": "主动雷达制导中距空空导弹",
        },
        {
            "name": "aim9x",
            "display_name": "AIM-9X Sidewinder",
            "missile_type": "aam",
            "guidance": "infrared",
            "max_speed": 850,
            "max_range": 35,
            "min_range": 0.5,
            "max_g": 60.0,
            "seeker_fov": 90,
            "seeker_range": 15,
            "kill_radius": 5,
            "description": "红外制导近距格斗弹",
        },
    ]
    
    for missile_data in default_missiles:
        existing = db.query(MissileModel).filter(MissileModel.name == missile_data["name"]).first()
        if not existing:
            missile = MissileModel(**missile_data)
            db.add(missile)
    
    db.commit()
    logger.info("默认飞机和导弹配置已创建")


def _create_default_scenarios(db):
    """创建默认场景"""
    from app.models.user import User
    from app.models.scenario import Scenario
    
    admin = db.query(User).filter(User.username == (settings.DEFAULT_ADMIN_USERNAME or "admin")).first()
    if not admin:
        return
    
    default_scenarios = [
        {
            "name": "1v1 基础空战",
            "description": "单机对抗基础训练场景",
            "scenario_type": "1v1",
            "config_file": "1v1/ShootMissile/HierarchySelfplay.yaml",
            "is_default": True,
            "user_id": admin.id,
        },
        {
            "name": "2v2 编队对抗",
            "description": "双机编队协同作战训练",
            "scenario_type": "2v2",
            "config_file": "2v2/ShootMissile/HierarchySelfplay.yaml",
            "is_default": True,
            "user_id": admin.id,
        },
        {
            "name": "航向保持任务",
            "description": "基础飞行控制训练",
            "scenario_type": "1",
            "config_file": "1/heading/heading.yaml",
            "is_default": True,
            "user_id": admin.id,
        },
    ]
    
    for scenario_data in default_scenarios:
        existing = db.query(Scenario).filter(Scenario.name == scenario_data["name"]).first()
        if not existing:
            scenario = Scenario(**scenario_data)
            db.add(scenario)
    
    db.commit()
    logger.info("默认场景配置已创建")
