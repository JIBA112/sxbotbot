import json
import os
from datetime import datetime

DB_FILE = "users.json"

def load_db():
    """載入數據庫"""
    if not os.path.exists(DB_FILE):
        return {}
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return {}

def save_db(data):
    """保存數據庫"""
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def save_user(user):
    """保存用戶信息"""
    db = load_db()
    user_id = str(user.id)
    db[user_id] = {
        "id": user.id,
        "first_name": user.first_name or "",
        "last_name": user.last_name or "",
        "username": user.username or "",
        "last_active": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }
    save_db(db)

def get_user(user_id):
    """獲取用戶信息"""
    db = load_db()
    return db.get(str(user_id))

def get_all_users():
    """獲取所有用戶"""
    return load_db()

def get_user_id_by_message_id(message_id):
    """通過消息ID查找用戶（用於回復映射）"""
    db = load_db()
    mapping = db.get("_message_mapping", {})
    return mapping.get(str(message_id))

def save_message_mapping(forwarded_message_id, original_user_id):
    """保存消息映射關係"""
    db = load_db()
    if "_message_mapping" not in db:
        db["_message_mapping"] = {}
    db["_message_mapping"][str(forwarded_message_id)] = original_user_id
    save_db(db)
