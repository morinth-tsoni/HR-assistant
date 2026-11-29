from hr_platform.surveys.collection import is_live_collection


def participation_notice(kind: str) -> dict[str, str]:
    suffix_ru = "" if is_live_collection() else " Используйте только вымышленные данные."
    suffix_kk = "" if is_live_collection() else " Тек ойдан шығарылған деректерді пайдаланыңыз."
    common_ru = f"Участие добровольное. Форма не запрашивает имя или учётную запись. Ответы сохраняются в платформе и доступны HR вашей компании. Общая ссылка допускает повторное прохождение.{suffix_ru}"
    common_kk = f"Қатысу ерікті. Нысан аты-жөніңізді немесе тіркелгіні сұрамайды. Жауаптар платформада сақталады және компанияңыздың HR маманына қолжетімді. Ортақ сілтемемен қайта жауап беруге болады.{suffix_kk}"
    personal_ru = f"Участие добровольное. Приглашение действует один раз. HR увидит факт участия. Ответ хранится отдельно, с названием отдела. Не указывайте имя и контакты в комментариях.{suffix_ru}"
    personal_kk = f"Қатысу ерікті. Шақыру бір рет қолданылады. HR қатысқаныңызды көреді. Жауабыңыз бөлім атауымен бөлек сақталады. Пікірде аты-жөніңіз бен байланыс деректеріңізді жазбаңыз.{suffix_kk}"
    return {"kind": kind, "notice_ru": personal_ru if kind == "personal" else common_ru, "notice_kk": personal_kk if kind == "personal" else common_kk}