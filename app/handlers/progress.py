"""
Handler for /progress command displaying personal achievement based on active amalan.
Supports period filtering: Today, Weekly (7 days), Monthly (default), Last Month, and Custom Date Range.
"""
import logging
from typing import Dict, Any, Optional
from telegram import Update
from telegram.ext import ContextTypes
from app.config import Config
from app.services.statistics import StatisticsService
from app.services.members import MembersService
from app.keyboards.common import (
    get_user_main_menu_keyboard,
    get_progress_keyboard,
)
from app.utils.datetime import (
    format_missing_dates_id,
    get_date_range_presets,
    parse_custom_date_range,
)

logger = logging.getLogger(__name__)


def format_progress_text(data: Dict[str, Any], period_key: str = "monthly") -> str:
    """Format personal progress report text for monthly or custom/preset period."""
    if period_key == "monthly" and "month_label" in data:
        lines = [
            f"📊 *Progress Bulan {data['month_label']}*\n",
            f"📅 Hari terisi: *{data['days_submitted']} dari {data['days_passed']} hari*",
        ]
    else:
        period_label = data.get("period_label", "Periode")
        start_date = data.get("start_date", "")
        end_date = data.get("end_date", "")
        date_range_str = (
            f"_{start_date} s/d {end_date}_"
            if start_date and end_date and start_date != end_date
            else (f"_{start_date}_" if start_date else "")
        )
        lines = [f"📊 *Progress Mutabaah: {period_label}*"]
        if date_range_str:
            lines.append(f"{date_range_str}\n")
        else:
            lines[-1] += "\n"
        lines.append(
            f"📅 Hari terisi: *{data['days_submitted']} dari {data['days_passed']} hari*"
        )

    missing_dates = data.get("missing_dates", [])
    if missing_dates:
        formatted_missing = format_missing_dates_id(missing_dates)
        lines.append(f"🔴 *Tanggal belum diisi ({len(missing_dates)} hari):*")
        lines.append(f"   👉 *{formatted_missing}*\n")
    else:
        if period_key == "monthly":
            lines.append("✅ *Alhamdulillah, semua hari bulan ini telah terisi!*\n")
        else:
            lines.append("✅ *Alhamdulillah, semua hari pada periode ini telah terisi!*\n")

    items = data.get("items", {})
    for key, item in items.items():
        icon = item.get("icon", "✨")
        name = item.get("name", key)
        actual = item.get("actual", 0)
        target = item.get("target", 0)
        unit = item.get("unit", "")
        pct = round(item.get("ratio", 0.0) * 100)

        lines.append(f"{icon} *{name}:*")
        berhalangan_days = item.get("berhalangan_days", 0)
        if berhalangan_days > 0:
            lines.append(
                f"   {actual} / {target} {unit} ({pct}%) • _🌸 {berhalangan_days} hari berhalangan_"
            )
        else:
            lines.append(f"   {actual} / {target} {unit} ({pct}%)")

    lines.append(
        f"\n🎯 *Tingkat Ketercapaian Target Keseluruhan:* *{data['completion_percentage']}%*"
    )
    return "\n".join(lines)


async def _fetch_user_progress(
    user_id: int,
    period_key: str = "monthly",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    period_label: Optional[str] = None,
) -> Dict[str, Any]:
    """Fetch personal progress data for the requested period."""
    stats_service = StatisticsService()
    if period_key == "monthly" and not start_date:
        return await stats_service.calculate_user_month_progress(user_id)

    presets = get_date_range_presets(Config.TIMEZONE)
    if not start_date or not end_date:
        preset = presets.get(period_key, presets["monthly"])
        start_date = preset["start_date"]
        end_date = preset["end_date"]
        period_label = preset["label"]

    return await stats_service.calculate_user_period_progress(
        user_id=user_id,
        start_date=start_date,
        end_date=end_date,
        period_label=period_label or f"{start_date} s/d {end_date}",
        period_key=period_key,
        tz_name=Config.TIMEZONE,
    )


async def _check_registered(update: Update, user_id: int) -> bool:
    """Verify user is registered; send warning if not."""
    members_service = MembersService()
    try:
        is_reg = await members_service.is_registered(user_id)
    except Exception as e:
        logger.error("Error checking registration for %s: %s", user_id, e)
        is_reg = False

    if not is_reg:
        msg = "⚠️ Anda belum terdaftar. Silakan ketik /start untuk mendaftar terlebih dahulu."
        if update.callback_query:
            await update.callback_query.message.reply_text(msg)
        elif update.message:
            await update.message.reply_text(msg)
        return False
    return True


async def progress_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Display user's personal progress.
    Defaults to current month, or accepts optional arguments:
    - /progress today / hari_ini
    - /progress weekly / pekan
    - /progress last_month / bulan_lalu
    - /progress 2026-10-01 - 2026-10-14 (custom date range)
    """
    user = update.effective_user
    if not user:
        return

    if update.callback_query:
        await update.callback_query.answer()

    if not await _check_registered(update, user.id):
        return

    if context and context.user_data is not None:
        context.user_data.pop("waiting_progress_custom_date", None)

    period_key = "monthly"
    start_date = None
    end_date = None
    period_label = None

    args = getattr(context, "args", None) if context else None
    if args:
        arg_str = " ".join(args).strip().lower()
        presets = get_date_range_presets(Config.TIMEZONE)
        if arg_str in ["today", "hari", "hari_ini"]:
            period_key = "today"
            p = presets["today"]
            start_date, end_date, period_label = p["start_date"], p["end_date"], p["label"]
        elif arg_str in ["weekly", "pekan", "minggu", "pekan_ini", "7hari"]:
            period_key = "weekly"
            p = presets["weekly"]
            start_date, end_date, period_label = p["start_date"], p["end_date"], p["label"]
        elif arg_str in ["last_month", "bulan_lalu"]:
            period_key = "last_month"
            p = presets["last_month"]
            start_date, end_date, period_label = p["start_date"], p["end_date"], p["label"]
        elif arg_str not in ["monthly", "bulan_ini", "bulan"]:
            custom_range = parse_custom_date_range(" ".join(args))
            if custom_range:
                period_key = "custom"
                start_date = custom_range["start_date"]
                end_date = custom_range["end_date"]
                period_label = custom_range["label"]

    try:
        data = await _fetch_user_progress(
            user_id=user.id,
            period_key=period_key,
            start_date=start_date,
            end_date=end_date,
            period_label=period_label,
        )
    except Exception as e:
        logger.error("Error calculating progress for %s: %s", user.id, e)
        err_msg = "⚠️ Maaf, terjadi kendala saat mengambil data progress dari Google Sheets."
        markup = await get_user_main_menu_keyboard(user.id)
        if update.callback_query:
            await update.callback_query.message.reply_text(err_msg, reply_markup=markup)
        else:
            await update.message.reply_text(err_msg, reply_markup=markup)
        return

    full_text = format_progress_text(data, period_key=period_key)
    reply_markup = get_progress_keyboard(
        has_missing=bool(data.get("missing_dates")),
        current_period_key=period_key,
    )

    if update.callback_query:
        await update.callback_query.message.reply_text(
            full_text,
            reply_markup=reply_markup,
            parse_mode="Markdown",
        )
    else:
        await update.message.reply_text(
            full_text,
            reply_markup=reply_markup,
            parse_mode="Markdown",
        )


async def handle_progress_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle period filter callback buttons on personal progress report."""
    query = update.callback_query
    if not query:
        return

    user = update.effective_user
    if not user:
        return

    cb_data = query.data or ""

    if not await _check_registered(update, user.id):
        await query.answer()
        return

    if cb_data == "progress_period_custom":
        await query.answer()
        context.user_data.pop("waiting_admin_custom_date", None)
        context.user_data.pop("waiting_murobbi_custom_date", None)
        context.user_data["waiting_progress_custom_date"] = True
        prompt = (
            "🔍 *Filter Tanggal / Rentang Bebas (Progress Saya)*\n\n"
            "Ketik tanggal atau rentang tanggal yang ingin Anda lihat progress-nya.\n\n"
            "Contoh format:\n"
            "• `2026-10-01 s/d 2026-10-14`\n"
            "• `2026-10-01 - 2026-10-14`\n"
            "• `01/10/2026 - 14/10/2026`\n"
            "• `2026-10-14` (satu tanggal saja)\n\n"
            "_Ketik /cancel untuk membatalkan._"
        )
        await query.message.reply_text(prompt, parse_mode="Markdown")
        return

    if cb_data in [
        "progress_period_today",
        "progress_period_weekly",
        "progress_period_monthly",
        "progress_period_last_month",
    ]:
        await query.answer()
        context.user_data.pop("waiting_progress_custom_date", None)
        period_key = cb_data.replace("progress_period_", "")

        try:
            data = await _fetch_user_progress(user_id=user.id, period_key=period_key)
        except Exception as e:
            logger.error("Error calculating progress for %s (%s): %s", user.id, period_key, e)
            await query.message.reply_text(
                "⚠️ Gagal mengambil data progress dari Google Sheets."
            )
            return

        full_text = format_progress_text(data, period_key=period_key)
        reply_markup = get_progress_keyboard(
            has_missing=bool(data.get("missing_dates")),
            current_period_key=period_key,
        )

        try:
            await query.edit_message_text(
                text=full_text,
                reply_markup=reply_markup,
                parse_mode="Markdown",
            )
        except Exception:
            await query.message.reply_text(
                text=full_text,
                reply_markup=reply_markup,
                parse_mode="Markdown",
            )


async def handle_progress_custom_date_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Process custom date or date range text input for personal progress."""
    if not context.user_data.get("waiting_progress_custom_date"):
        return

    user = update.effective_user
    if not user:
        context.user_data.pop("waiting_progress_custom_date", None)
        return

    text = update.message.text.strip() if update.message and update.message.text else ""
    parsed = parse_custom_date_range(text)

    if not parsed:
        await update.message.reply_text(
            "⚠️ Format tanggal tidak dikenali.\n"
            "Gunakan format: `YYYY-MM-DD s/d YYYY-MM-DD`, `DD/MM/YYYY - DD/MM/YYYY`, atau satu tanggal `YYYY-MM-DD`.\n"
            "Contoh: `2026-10-01 - 2026-10-14`",
            parse_mode="Markdown",
        )
        return

    context.user_data.pop("waiting_progress_custom_date", None)

    try:
        data = await _fetch_user_progress(
            user_id=user.id,
            period_key="custom",
            start_date=parsed["start_date"],
            end_date=parsed["end_date"],
            period_label=parsed["label"],
        )
    except Exception as e:
        logger.error("Error calculating custom progress for %s: %s", user.id, e)
        await update.message.reply_text(
            "⚠️ Terjadi kesalahan saat mengambil data progress dari Google Sheets."
        )
        return

    full_text = format_progress_text(data, period_key="custom")
    reply_markup = get_progress_keyboard(
        has_missing=bool(data.get("missing_dates")),
        current_period_key="custom",
    )
    await update.message.reply_text(
        full_text,
        reply_markup=reply_markup,
        parse_mode="Markdown",
    )
