#!/usr/bin/env python3
"""
Telegram 雙向轉發機器人
功能：用戶 <-> 管理員 雙向消息轉發
"""

import logging
from telegram import Update, ForceReply
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    filters,
    ContextTypes,
)
from config import BOT_TOKEN, ADMIN_CHAT_ID, WELCOME_MESSAGE, ADMIN_NOTIFY
from database import save_user, get_user, save_message_mapping, get_user_id_by_message_id

# 設置日誌
logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
    handlers=[
        logging.FileHandler("bot.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)


# ==================== 工具函數 ====================

def get_user_info(user) -> str:
    """獲取用戶信息字符串"""
    name = user.first_name or ""
    if user.last_name:
        name += f" {user.last_name}"
    username = f"@{user.username}" if user.username else "無用戶名"
    return f"👤 {name} | {username} | ID: `{user.id}`"


def is_admin(user_id: int) -> bool:
    """判斷是否是管理員"""
    return user_id == ADMIN_CHAT_ID


# ==================== 命令處理 ====================

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """處理 /start 命令"""
    user = update.effective_user
    save_user(user)
    
    if is_admin(user.id):
        await update.message.reply_text(
            "🔧 *管理員模式*\n\n"
            "直接回復用戶轉發的消息即可回復用戶\n\n"
            "可用命令：\n"
            "/users - 查看所有用戶\n"
            "/broadcast - 廣播消息",
            parse_mode="Markdown"
        )
    else:
        await update.message.reply_text(WELCOME_MESSAGE)
        # 通知管理員有新用戶
        await context.bot.send_message(
            chat_id=ADMIN_CHAT_ID,
            text=f"🆕 新用戶啟動機器人\n{get_user_info(user)}",
            parse_mode="Markdown"
        )


async def users_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """查看所有用戶（僅管理員）"""
    if not is_admin(update.effective_user.id):
        return
    
    from database import get_all_users
    db = get_all_users()
    
    # 過濾掉系統鍵
    users = {k: v for k, v in db.items() if not k.startswith("_")}
    
    if not users:
        await update.message.reply_text("暫無用戶記錄")
        return
    
    text = f"📋 *用戶列表* (共 {len(users)} 人)\n\n"
    for uid, info in users.items():
        name = info.get("first_name", "") + " " + info.get("last_name", "")
        username = f"@{info['username']}" if info.get("username") else "無"
        text += f"• {name.strip()} | {username} | `{uid}`\n"
        text += f"  最後活躍：{info.get('last_active', '未知')}\n\n"
    
    await update.message.reply_text(text, parse_mode="Markdown")


async def broadcast_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """廣播消息給所有用戶（僅管理員）"""
    if not is_admin(update.effective_user.id):
        return
    
    if not context.args:
        await update.message.reply_text(
            "用法：/broadcast 你要廣播的消息內容"
        )
        return
    
    from database import get_all_users
    broadcast_text = " ".join(context.args)
    db = get_all_users()
    users = {k: v for k, v in db.items() if not k.startswith("_")}
    
    success = 0
    failed = 0
    
    for uid in users:
        try:
            await context.bot.send_message(
                chat_id=int(uid),
                text=f"📢 *系統通知*\n\n{broadcast_text}",
                parse_mode="Markdown"
            )
            success += 1
        except Exception as e:
            logger.error(f"廣播失敗 {uid}: {e}")
            failed += 1
    
    await update.message.reply_text(
        f"✅ 廣播完成\n成功：{success} | 失敗：{failed}"
    )


# ==================== 消息處理 ====================

async def handle_user_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """處理普通用戶消息 → 轉發給管理員"""
    user = update.effective_user
    message = update.message
    save_user(user)
    
    user_info = get_user_info(user)
    header = f"{ADMIN_NOTIFY}\n{user_info}\n{'─'*30}"
    
    try:
        # 發送用戶信息頭部
        await context.bot.send_message(
            chat_id=ADMIN_CHAT_ID,
            text=header,
            parse_mode="Markdown"
        )
        
        # 轉發原始消息
        forwarded = await message.forward(chat_id=ADMIN_CHAT_ID)
        
        # 保存消息映射（用於回復）
        save_message_mapping(forwarded.message_id, user.id)
        
        # 告知用戶消息已收到
        await message.reply_text("✅ 消息已收到，我們會盡快回復您！")
        
    except Exception as e:
        logger.error(f"轉發用戶消息失敗: {e}")
        await message.reply_text("❌ 消息發送失敗，請稍後重試")


async def handle_admin_reply(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """處理管理員回復 → 轉發給對應用戶"""
    message = update.message
    
    # 必須是回復消息
    if not message.reply_to_message:
        await message.reply_text(
            "⚠️ 請直接回復用戶的消息來回復用戶\n"
            "（長按消息 → 回復）"
        )
        return
    
    # 查找原始用戶
    replied_msg_id = message.reply_to_message.message_id
    target_user_id = get_user_id_by_message_id(replied_msg_id)
    
    if not target_user_id:
        await message.reply_text(
            "❌ 找不到對應的用戶\n"
            "可能是舊消息，請讓用戶重新發送消息"
        )
        return
    
    try:
        # 根據消息類型轉發
        sent = await forward_message_to_user(
            context, target_user_id, message
        )
        
        if sent:
            await message.reply_text(f"✅ 回復已發送給用戶 `{target_user_id}`", 
                                     parse_mode="Markdown")
        
    except Exception as e:
        logger.error(f"回復用戶失敗: {e}")
        await message.reply_text(f"❌ 發送失敗：{str(e)}")


async def forward_message_to_user(context, user_id: int, message):
    """將消息轉發給用戶（支持多種類型）"""
    
    # 文字消息
    if message.text:
        return await context.bot.send_message(
            chat_id=user_id,
            text=f"💬 *客服回復：*\n\n{message.text}",
            parse_mode="Markdown"
        )
    
    # 圖片
    elif message.photo:
        photo = message.photo[-1]  # 最高質量
        caption = f"💬 客服回復：\n{message.caption}" if message.caption else "💬 客服回復："
        return await context.bot.send_photo(
            chat_id=user_id,
            photo=photo.file_id,
            caption=caption
        )
    
    # 文件/文檔
    elif message.document:
        caption = f"💬 客服回復：\n{message.caption}" if message.caption else "💬 客服回復："
        return await context.bot.send_document(
            chat_id=user_id,
            document=message.document.file_id,
            caption=caption
        )
    
    # 語音
    elif message.voice:
        return await context.bot.send_voice(
            chat_id=user_id,
            voice=message.voice.file_id,
            caption="💬 客服語音回復"
        )
    
    # 視頻
    elif message.video:
        caption = f"💬 客服回復：\n{message.caption}" if message.caption else "💬 客服回復："
        return await context.bot.send_video(
            chat_id=user_id,
            video=message.video.file_id,
            caption=caption
        )
    
    # 貼圖
    elif message.sticker:
        return await context.bot.send_sticker(
            chat_id=user_id,
            sticker=message.sticker.file_id
        )
    
    # 音頻
    elif message.audio:
        caption = f"💬 客服回復：\n{message.caption}" if message.caption else "💬 客服回復："
        return await context.bot.send_audio(
            chat_id=user_id,
            audio=message.audio.file_id,
            caption=caption
        )
    
    else:
        await context.bot.send_message(
            chat_id=user_id,
            text="💬 客服回復了一條暫不支持的消息類型"
        )
        return None


# ==================== 主消息路由 ====================

async def route_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """路由消息：區分管理員和普通用戶"""
    user = update.effective_user
    
    if is_admin(user.id):
        await handle_admin_reply(update, context)
    else:
        await handle_user_message(update, context)


# ==================== 主程序 ====================

def main():
    """啟動機器人"""
    print("=" * 50)
    print("  Telegram 雙向轉發機器人")
    print("=" * 50)
    print(f"  管理員 ID: {ADMIN_CHAT_ID}")
    print("  正在啟動...")
    print("=" * 50)
    
    # 創建應用
    app = Application.builder().token(BOT_TOKEN).build()
    
    # 注冊命令
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("users", users_command))
    app.add_handler(CommandHandler("broadcast", broadcast_command))
    
    # 注冊消息處理（所有類型）
    app.add_handler(MessageHandler(
        filters.ALL & ~filters.COMMAND,
        route_message
    ))
    
    print("  ✅ 機器人已啟動！按 Ctrl+C 停止")
    print("=" * 50)
    
    # 開始輪詢
    app.run_polling(
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=True  # 忽略啟動前的消息
    )


if __name__ == "__main__":
    main()
