from hr_platform.surveys.schemas import QuestionType, Scenario, SurveyQuestion, SurveyTemplateRead


def _scale_question(question_id: str, text_ru: str, text_kk: str) -> SurveyQuestion:
    return SurveyQuestion(
        id=question_id,
        type=QuestionType.SCALE,
        text_ru=text_ru,
        text_kk=text_kk,
        required=True,
        scale_min=1,
        scale_max=5,
    )


def _text_question(question_id: str, text_ru: str, text_kk: str, required: bool = False) -> SurveyQuestion:
    return SurveyQuestion(
        id=question_id,
        type=QuestionType.TEXT,
        text_ru=text_ru,
        text_kk=text_kk,
        required=required,
    )


SURVEY_TEMPLATES: dict[Scenario, SurveyTemplateRead] = {
    Scenario.EXIT: SurveyTemplateRead(
        scenario=Scenario.EXIT,
        title_ru="Причины ухода",
        title_kk="Жұмыстан кету себептері",
        description_ru="Черновая основа для разговора о причинах ухода; персональный сбор появится на этапе 4.",
        description_kk="Жұмыстан кету себептері туралы әңгімеге арналған бастапқы нұсқа.",
        questions=[
            _text_question("exit-reasons", "Что повлияло на решение уйти?", "Жұмыстан кету шешіміне не әсер етті?", required=True),
            _text_question("exit-improvement", "Что компания могла бы улучшить?", "Компания нені жақсарта алады?"),
        ],
    ),
    Scenario.ONBOARDING: SurveyTemplateRead(
        scenario=Scenario.ONBOARDING,
        title_ru="Адаптация нового сотрудника",
        title_kk="Жаңа қызметкердің бейімделуі",
        description_ru="Понять, насколько понятными и поддерживающими были первые этапы работы.",
        description_kk="Жұмыстың алғашқы кезеңдері қаншалықты түсінікті әрі қолдаушы болғанын анықтау.",
        questions=[
            _scale_question(
                "onboarding-role-clarity",
                "Мне были понятны ожидания от моей роли.",
                "Менің рөлімнен не күтілетіні маған түсінікті болды.",
            ),
            _scale_question(
                "onboarding-support",
                "Я знал(а), к кому обратиться за помощью.",
                "Көмек алу үшін кімге жүгіну керегін білдім.",
            ),
            _scale_question(
                "onboarding-tools",
                "У меня были необходимые доступы и инструменты для работы.",
                "Жұмыс істеуге қажетті қолжетімділіктер мен құралдарым болды.",
            ),
            _text_question(
                "onboarding-improvement",
                "Что помогло бы сделать первые недели лучше?",
                "Алғашқы апталарды жақсартуға не көмектесер еді?",
            ),
        ],
    ),
    Scenario.RETENTION: SurveyTemplateRead(
        scenario=Scenario.RETENTION,
        title_ru="Факторы удержания",
        title_kk="Қызметкерлерді ұстап қалу факторлары",
        description_ru="Изучить рабочие условия, которые поддерживают вовлечённость и желание продолжать работу.",
        description_kk="Жұмысқа деген ынта мен жұмысты жалғастыру ниетіне әсер ететін жағдайларды зерттеу.",
        questions=[
            _scale_question(
                "retention-growth",
                "Я вижу возможности профессионального развития в компании.",
                "Компанияда кәсіби даму мүмкіндіктерін көріп отырмын.",
            ),
            _scale_question(
                "retention-workload",
                "Моя текущая рабочая нагрузка посильна.",
                "Қазіргі жұмыс жүктемем көтеруге болатын деңгейде.",
            ),
            _scale_question(
                "retention-recognition",
                "Мой вклад в работу замечают и ценят.",
                "Жұмысқа қосқан үлесім байқалып, бағаланады.",
            ),
            _text_question(
                "retention-change",
                "Какое изменение сильнее всего улучшило бы ваш опыт работы?",
                "Қандай өзгеріс жұмыс тәжірибеңізді көбірек жақсартар еді?",
            ),
        ],
    ),
    Scenario.PULSE: SurveyTemplateRead(
        scenario=Scenario.PULSE,
        title_ru="Пульс команды",
        title_kk="Команданың ахуалы",
        description_ru="Коротко проверить текущую ясность приоритетов, поддержку и препятствия в работе.",
        description_kk="Басымдықтардың анықтығын, қолдауды және жұмыс кедергілерін қысқаша тексеру.",
        questions=[
            _scale_question(
                "pulse-priorities",
                "Я понимаю текущие приоритеты команды.",
                "Команданың қазіргі басымдықтарын түсінемін.",
            ),
            _scale_question(
                "pulse-support",
                "Когда возникает трудность, я могу получить необходимую помощь.",
                "Қиындық туындағанда қажетті көмек ала аламын.",
            ),
            _scale_question(
                "pulse-workload",
                "У меня достаточно времени, чтобы качественно выполнять работу.",
                "Жұмысты сапалы орындауға уақытым жеткілікті.",
            ),
            _text_question(
                "pulse-obstacle",
                "Что сейчас больше всего мешает вашей работе?",
                "Қазір жұмысыңызға ең көп кедергі келтіретін не?",
            ),
        ],
    ),
    Scenario.DEPARTMENT_PROCESSES: SurveyTemplateRead(
        scenario=Scenario.DEPARTMENT_PROCESSES,
        title_ru="Процессы отдела",
        title_kk="Бөлім процестері",
        description_ru="Найти этапы и правила работы отдела, которые требуют уточнения или улучшения.",
        description_kk="Бөлім жұмысындағы нақтылауды немесе жақсартуды қажет ететін кезеңдер мен ережелерді анықтау.",
        questions=[
            _scale_question(
                "process-ownership",
                "В наших процессах понятно, кто отвечает за каждый этап.",
                "Процестеріміздің әр кезеңіне кім жауап беретіні түсінікті.",
            ),
            _scale_question(
                "process-tools",
                "Используемые инструменты помогают выполнять задачи отдела.",
                "Қолданатын құралдар бөлім тапсырмаларын орындауға көмектеседі.",
            ),
            _scale_question(
                "process-handoffs",
                "Передача задач между коллегами проходит понятно и без лишних задержек.",
                "Әріптестер арасындағы тапсырма беру түсінікті және артық кідіріссіз өтеді.",
            ),
            _text_question(
                "process-bottleneck",
                "На каком этапе чаще всего возникает задержка или лишняя работа?",
                "Қай кезеңде кідіріс немесе артық жұмыс жиі туындайды?",
            ),
        ],
    ),
}
