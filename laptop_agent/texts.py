TEXTS = {
    "consent_request": {
        "en": (
            "Before I book, I need your consent to store personal data. Under shop rule P10 we store only "
            "your name, phone number and booking history, and use them only to process bookings.\n"
            'Do you agree? Reply "yes" or "no".'
        ),
        "ru": (
            "Перед бронированием нужно ваше согласие на хранение персональных данных. По правилу магазина P10 "
            "мы храним только имя, номер телефона и историю бронирований и используем их только для обработки броней.\n"
            "Вы согласны? Ответьте «да» или «нет»."
        ),
        "uz": (
            "Band qilishdan oldin shaxsiy ma'lumotlaringizni saqlashga roziligingiz kerak. Do'kon qoidasi P10 "
            "bo'yicha biz faqat ismingiz, telefon raqamingiz va bronlar tarixini saqlaymiz va ulardan faqat "
            "bronlarni rasmiylashtirish uchun foydalanamiz.\n"
            "Rozimisiz? \"ha\" yoki \"yo'q\" deb javob bering."
        ),
    },
    "booking_summary": {
        "en": (
            "Booking summary:\n"
            "- Laptop: {title} ({offer_no})\n"
            "- Quantity: {quantity}\n"
            "- Unit price: {unit_price}\n"
            "- Total: {total}\n"
            "- Name: {name}\n"
            "- Phone: {phone}\n"
            "- Hold: {hold_hours} hours after confirmation\n"
            'Shall I book it? Reply "yes" to confirm or "no" to cancel.'
        ),
        "ru": (
            "Сводка брони:\n"
            "- Ноутбук: {title} ({offer_no})\n"
            "- Количество: {quantity}\n"
            "- Цена за штуку: {unit_price}\n"
            "- Итого: {total}\n"
            "- Имя: {name}\n"
            "- Телефон: {phone}\n"
            "- Срок брони: {hold_hours} часов после подтверждения\n"
            "Бронировать? Ответьте «да» для подтверждения или «нет» для отмены."
        ),
        "uz": (
            "Bron ma'lumotlari:\n"
            "- Noutbuk: {title} ({offer_no})\n"
            "- Soni: {quantity}\n"
            "- Bir dona narxi: {unit_price}\n"
            "- Jami: {total}\n"
            "- Ism: {name}\n"
            "- Telefon: {phone}\n"
            "- Saqlash muddati: tasdiqlangandan keyin {hold_hours} soat\n"
            "Band qilaymi? Tasdiqlash uchun \"ha\", bekor qilish uchun \"yo'q\" deb yozing."
        ),
    },
    "change_summary": {
        "en": (
            "Change of booking {booking_id}:\n"
            "- Now: {old_title} ({old_offer_no}) x {old_quantity} = {old_total}\n"
            "- New: {new_title} ({new_offer_no}) x {new_quantity} = {new_total}\n"
            "The hold end stays the same: {expires_at} (Tashkent time).\n"
            'Change it? Reply "yes" or "no".'
        ),
        "ru": (
            "Изменение брони {booking_id}:\n"
            "- Сейчас: {old_title} ({old_offer_no}) x {old_quantity} = {old_total}\n"
            "- Будет: {new_title} ({new_offer_no}) x {new_quantity} = {new_total}\n"
            "Срок брони не меняется: до {expires_at} (по Ташкенту).\n"
            "Изменить? Ответьте «да» или «нет»."
        ),
        "uz": (
            "{booking_id} bronini o'zgartirish:\n"
            "- Hozir: {old_title} ({old_offer_no}) x {old_quantity} = {old_total}\n"
            "- Yangi: {new_title} ({new_offer_no}) x {new_quantity} = {new_total}\n"
            "Saqlash muddati o'zgarmaydi: {expires_at} gacha (Toshkent vaqti).\n"
            "O'zgartiraymi? \"ha\" yoki \"yo'q\" deb javob bering."
        ),
    },
    "cancel_summary": {
        "en": 'Cancel booking {booking_id}: {title} ({offer_no}) x {quantity}, total {total}.\nCancel it? Reply "yes" or "no".',
        "ru": "Отмена брони {booking_id}: {title} ({offer_no}) x {quantity}, итого {total}.\nОтменить? Ответьте «да» или «нет».",
        "uz": "{booking_id} bronini bekor qilish: {title} ({offer_no}) x {quantity}, jami {total}.\nBekor qilaymi? \"ha\" yoki \"yo'q\" deb javob bering.",
    },
    "booked": {
        "en": "Booked. Booking ID: {booking_id}. The laptop is held until {expires_at} (Tashkent time). Pay and collect it at the shop during working hours.",
        "ru": "Бронь оформлена. Номер брони: {booking_id}. Ноутбук держим до {expires_at} (по Ташкенту). Оплата и получение — в магазине в рабочее время.",
        "uz": "Bron qilindi. Bron raqami: {booking_id}. Noutbuk {expires_at} gacha (Toshkent vaqti) saqlanadi. To'lov va olib ketish — do'konda ish vaqtida.",
    },
    "changed": {
        "en": "Booking {booking_id} is changed: {title} ({offer_no}) x {quantity}, total {total}. Held until {expires_at} (Tashkent time).",
        "ru": "Бронь {booking_id} изменена: {title} ({offer_no}) x {quantity}, итого {total}. Держим до {expires_at} (по Ташкенту).",
        "uz": "{booking_id} broni o'zgartirildi: {title} ({offer_no}) x {quantity}, jami {total}. {expires_at} gacha (Toshkent vaqti) saqlanadi.",
    },
    "cancelled": {
        "en": "Booking {booking_id} is cancelled.",
        "ru": "Бронь {booking_id} отменена.",
        "uz": "{booking_id} broni bekor qilindi.",
    },
    "declined": {
        "en": "Okay, nothing was saved or changed.",
        "ru": "Хорошо, ничего не сохранено и не изменено.",
        "uz": "Yaxshi, hech narsa saqlanmadi va o'zgartirilmadi.",
    },
    "consent_declined": {
        "en": "Understood. Without your consent I cannot store your data, so I cannot book. I can still help you choose a laptop.",
        "ru": "Понятно. Без согласия я не могу сохранить ваши данные, поэтому не могу оформить бронь. Помочь с выбором ноутбука могу.",
        "uz": "Tushunarli. Roziligingizsiz ma'lumotlaringizni saqlay olmayman, shuning uchun bron qila olmayman. Noutbuk tanlashda yordam bera olaman.",
    },
    "consent_saved": {
        "en": "Thank you, your consent is saved.",
        "ru": "Спасибо, согласие сохранено.",
        "uz": "Rahmat, roziligingiz saqlandi.",
    },
    "refreshed": {
        "en": "The previous summary is no longer valid (more than 15 minutes passed, it was not the last message, or the price or stock changed). Here is an updated one:",
        "ru": "Предыдущая сводка больше не действует (прошло больше 15 минут, она была не последним сообщением или изменились цена или остаток). Вот обновлённая:",
        "uz": "Oldingi ma'lumotlar endi amal qilmaydi (15 daqiqadan ko'p o'tdi, u oxirgi xabar emas edi yoki narx yoki qoldiq o'zgardi). Mana yangilangani:",
    },
    "refresh_failed": {
        "en": "The previous summary is no longer valid, and this action is no longer possible (for example, the laptop is out of stock or the booking is no longer active). Nothing was saved. Tell me what you would like to do.",
        "ru": "Предыдущая сводка больше не действует, и это действие уже невозможно (например, ноутбука нет в наличии или бронь уже не активна). Ничего не сохранено. Скажите, что вы хотите сделать.",
        "uz": "Oldingi ma'lumotlar endi amal qilmaydi va bu amalni bajarib bo'lmaydi (masalan, noutbuk qolmagan yoki bron endi faol emas). Hech narsa saqlanmadi. Nima qilishni xohlaysiz?",
    },
}


def render(key: str, language: str, **values) -> str:
    variants = TEXTS[key]
    return variants.get(language, variants["en"]).format(**values)
