# 标识这是一个python包，把更深层次的类、方法等提到包级别，方便其他文件导入
# services/__init__.py
from services.sync_service import SyncService, sync_service
from services.user_service import UserService, user_service

__all__ = ["SyncService", "sync_service", "UserService", "user_service"]