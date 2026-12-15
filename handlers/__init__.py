"""Barcha handler (buyruq) modullari. Tartib MUHIM: activity eng oxirida turishi kerak."""


def get_routers():
    from . import (
        donat_pack,
        personal_menu,
        admin_tugma,
        activity,
        admin,
        adminx,
        call,
        daily,
        donate,
        errors,
        fun,
        games,
        growth,
        gshop,
        mafia,
        menu,
        moderation,
        play,
        premium,
        profile,
        quests,
        rps,
        shop,
        solo,
        taxt,
        weekly,
        xo,
    )

    import v5
    import gotquiz
    import game_addons
    import taxtshop
    import jonli
    import subscription

    return [
        subscription.router,  # 🔒 majburiy obuna («✅ Tekshirish»)
        donat_pack.router,
        personal_menu.router,
        admin_tugma.router,
        errors.router,
        v5.router,  # v5: faollik/referal, VIP, klan, bozor, admin
        menu.router,
        premium.router,  # donate dan OLDIN: premium to'lovlarini o'zi ushlaydi
        growth.router,  # Pro to'lovlari ham donate dan OLDIN turishi kerak
        quests.router,
        profile.router,
        gotquiz.router,  # Taxtlar viktorinasi (games.router dagi umumiy poll_answer dan OLDIN)
        game_addons.router,
        play.router,  # 🎮 lichkadagi o'yin markazi (botga qarshi / do'stlar bilan)
        solo.router,  # 🎭 Mafia/Taxt yakka rejimi (botlarga qarshi)
        games.router,
        rps.router,
        xo.router,
        mafia.router,
        taxt.router,
        taxtshop.router,
        weekly.router,  # 🗓 /hafta va haftalik tadbir tugmalari
        jonli.router,
        call.router,
        fun.router,
        gshop.router,
        adminx.router,
        moderation.router,
        admin.router,
        donate.router,
        shop.router,
        daily.router,
        activity.router,  # ENG OXIRIDA: oddiy xabarlarni hisoblaydi
    ]
