"""Authored fictional data, installed once atomically in an isolated demo only."""
from copy import deepcopy
from datetime import UTC, date, datetime, time, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5
from types import SimpleNamespace

from sqlalchemy import select

from hr_platform.actions.models import HRAction, ActionEvent
from hr_platform.actions.schemas import ActionCreate, ActionFields
from hr_platform.actions.service import action_snapshot, check_source, command_hash, update_fields
from hr_platform.auth.models import HRUser
from hr_platform.auth.security import new_token
from hr_platform.cases.models import SurveyCase, SurveyInvitation
from hr_platform.database import InstanceSettings, require_demo_database
from hr_platform.demo.directory import install_directory
from hr_platform.demo.models import DemoDataset
from hr_platform.surveys.analysis import calculate_analysis, checked_themes
from hr_platform.surveys.analysis_router import ManualTheme
from hr_platform.surveys.catalog import TEMPLATE_CATALOG
from hr_platform.surveys.models import AnalysisVersion, Survey, SurveyResponse, SurveySeries
from hr_platform.surveys.participation import participation_notice
from hr_platform.surveys.public_router import validate_answers
from hr_platform.surveys.schemas import PublicResponseCreate, SurveyCreate

DATASET_ID = "keruen-lab-v1"


def fid(key):
    return str(uuid5(NAMESPACE_URL, "hr-platform:showcase:v1:" + key))


ONBOARDING_TEXT = [
 ("Доступ к учебному стенду появился на третий день; помог наставник.", "Оқу ортасына қолжетімділік үшінші күні берілді; тәлімгер көмектесті."),
 ("Не хватило списка контактов команды; задачи понятны.", "Командадағы байланысатын адамдар тізімі жетіспеді; міндеттер түсінікті."),
 ("Хочу заранее видеть план первой недели и список доступов.", "Алғашқы апта жоспары мен қолжетімділік тізімін алдын ала көргім келеді."),
 ("Наставник ответил на вопросы, инструменты были готовы.", "Тәлімгер сұрақтарға жауап берді, құралдар дайын болды."),
 ("Полезно было бы отдельно обсудить ожидания от первой задачи.", "Алғашқы міндеттен не күтілетінін бөлек талқылау пайдалы болар еді."),
 ("Нужна короткая инструкция по рабочим системам.", "Жұмыс жүйелері бойынша қысқа нұсқаулық қажет."),
]
EXIT_TEXT = [
 ("Не вижу следующего шага в карьере; нагрузка была приемлемой.", "Мансаптағы келесі қадамды көрмеймін; жүктеме қолайлы болды."),
 ("Переезжаю в другой город по личным причинам; команда поддерживала.", "Жеке себептермен басқа қалаға көшемін; команда қолдау көрсетті."),
 ("Хочу сменить профессиональную сферу и получить новый опыт.", "Кәсіби саламды ауыстырып, жаңа тәжірибе алғым келеді."),
 ("Нужны понятные правила обсуждения развития и пересмотра оплаты.", "Даму мен еңбекақыны қайта қарауды талқылаудың түсінікті ережелері қажет."),
 ("Частая смена приоритетов мешала планировать работу.", "Басымдықтардың жиі өзгеруі жұмысты жоспарлауға кедергі болды."),
 ("Ухожу по семейным обстоятельствам; условия работы устраивали.", "Отбасылық жағдайларға байланысты кетемін; жұмыс жағдайлары қанағаттандырды."),
]


def install_showcase(database, owner_email, *, acknowledged=False, anchor_date=None):
    if not acknowledged:
        raise ValueError("Explicit synthetic acknowledgement is required")
    require_demo_database(database)
    anchor = anchor_date or datetime.now(UTC).date()
    if anchor > datetime.now(UTC).date():
        raise ValueError("The scenario date cannot be in the future")
    try:
        database.scalar(select(InstanceSettings).where(InstanceSettings.id == 1).with_for_update())
        user = database.scalar(select(HRUser).where(HRUser.email == owner_email.strip().lower(), HRUser.is_active.is_(True)))
        if not user:
            raise ValueError("Choose an existing active HR author")
        previous = database.get(DemoDataset, DATASET_ID)
        if previous:
            if previous.version == 1:
                previous.manifest = install_directory(database,user,previous.anchor_date,previous.manifest)
                previous.version = 2
                database.commit()
            if previous.version != 2:
                raise ValueError("Installed showcase version differs; use a new separate demo database")
            return {"created": False, **previous.manifest, "anchor_date": previous.anchor_date.isoformat()}
        owned = [fid(key) for key in ["onboarding-1", "onboarding-2", "onboarding-live", "pulse-1", "pulse-2", "pulse-live", "pulse-draft", "exit-1", "exit-2", "exit-live"]]
        if database.scalar(select(Survey.id).where(Survey.id.in_(owned)).limit(1)):
            raise ValueError("Showcase objects exist without installation provenance; nothing was overwritten")
        context = SimpleNamespace(user=user)
        def at(age, minute=0):
            return min(datetime.combine(anchor - timedelta(days=age), time(9), UTC) + timedelta(minutes=minute), datetime.now(UTC))
        surveys, cases, versions, answers, actions = {}, {}, {}, {}, {}
        company_context = "Полностью вымышленная компания «Керуен Лаб», 72 сотрудника в контексте истории, разработка и клиентский сервис. Численность не равна базе ответов."
        objectives = {"onboarding": "Проверить готовность доступов и ясность первых задач.", "pulse": "Понять, какие условия мешают выполнять работу качественно.", "exit": "Систематизировать названные причины ухода без обобщения на компанию."}
        def survey(key, template_id, title, age, status, parent=None, changed=False, close_age=None):
            template = TEMPLATE_CATALOG[template_id]
            questions = [q.model_dump(mode="json") for q in template.questions]
            if changed:
                questions[0]["text_ru"] = "Мне понятны приоритеты команды. 1 — совсем не согласен, 5 — полностью согласен."
                questions[0]["text_kk"] = "Команданың басымдықтары түсінікті. 1 — мүлдем келіспеймін, 5 — толық келісемін."
            close_age = age-1 if close_age is None else close_age
            validated = SurveyCreate(title=title, scenario=template.scenario, template_id=template_id, questions=questions)
            row = Survey(id=fid(key), created_by_id=user.id, title=validated.title, scenario=template.scenario.value, template_id=template_id, template_version=1, collection_kind="common" if template.scenario == "pulse" else "personal", objective=objectives[template.scenario.value], company_context=company_context, status=status, questions=questions, revision=1 if status == "draft" else 2 if status == "published" else 3, created_at=at(age+1), updated_at=at(close_age) if status == "closed" else at(age), published_questions=deepcopy(questions) if status != "draft" else None, published_at=at(age) if status != "draft" else None, closed_at=at(close_age) if status == "closed" else None, participation_notice=participation_notice("common" if template.scenario == "pulse" else "personal") if status != "draft" else None, public_token=new_token() if status == "published" and template.scenario == "pulse" else None)
            if parent:
                root = surveys[parent]
                if not root.series_id:
                    series = SurveySeries(id=fid(parent+":series"), scenario=root.scenario, title=root.title, baseline={"questions":deepcopy(root.published_questions),"objective":root.objective,"company_context":root.company_context}, created_by_id=user.id, created_at=root.created_at)
                    database.add(series); database.flush(); root.series_id=series.id
                row.series_id=root.series_id; row.repeated_from_id=root.id
            database.add(row); database.flush(); surveys[key]=row
            return row
        for scenario, names in [("onboarding", ["Алия Нурланова", "Данияр Асанов", "Мадина Тулегенова", "Тимур Сериков", "Айдана Омарова", "Руслан Муханов", "Сауле Каримова"]), ("exit", ["Арман Беков", "Жанна Садыкова", "Ерлан Иманов", "Амина Талгатова", "Максат Нуров", "Динара Алимова", "Асет Рахимов"])]:
            for i,name in enumerate(names):
                key=f"{scenario}-case-{i}"
                row=SurveyCase(id=fid(key),case_type=scenario,person_name="Демо — "+name,event_date=anchor-timedelta(days=35 if scenario=="onboarding" else 60 if i<3 else 14 if i<6 else 1),department="Разработка" if i%2==0 else "Клиентский сервис",context="Вымышленный случай для обсуждения процесса HR; не данные сотрудника.",responsible_hr_id=user.id,created_by_id=user.id,created_at=at(70),updated_at=at(1))
                database.add(row);cases[key]=row
        database.flush()
        survey("onboarding-1","onboarding_week1","Керуен Лаб · первая неделя",28,"closed")
        survey("onboarding-2","onboarding_week1","Керуен Лаб · повторная проверка старта",21,"closed",parent="onboarding-1")
        survey("onboarding-live","onboarding_month1","Керуен Лаб · первый месяц: сбор открыт",3,"published")
        survey("pulse-1","pulse_workload","Керуен Лаб · пульс: первая волна",35,"closed")
        survey("pulse-2","pulse_workload","Керуен Лаб · пульс: повторная волна",14,"closed",parent="pulse-1")
        survey("pulse-live","pulse_workload","Керуен Лаб · пульс: ответьте сами",2,"published",parent="pulse-2")
        survey("pulse-draft","pulse_workload","Керуен Лаб · другой вопрос: проверить сравнение",0,"draft",parent="pulse-2",changed=True)
        survey("exit-1","exit_reasons","Керуен Лаб · причины ухода: ранний период",70,"closed",close_age=55)
        survey("exit-2","exit_reasons","Керуен Лаб · причины ухода: последний период",22,"closed",parent="exit-1",close_age=13)
        survey("exit-live","exit_reasons","Керуен Лаб · беседа об уходе: сбор открыт",2,"published")
        def invite(skey,casekey):
            s,c=surveys[skey],cases[casekey]
            row=SurveyInvitation(id=fid(skey+":"+casekey+":invite"),survey_id=s.id,case_id=c.id,person_name_snapshot=c.person_name,created_at=s.published_at)
            database.add(row);database.flush();return row
        def answer(skey,index,values,age,casekey=None):
            s=surveys[skey]; invitation=invite(skey,casekey) if casekey else None
            language="kk" if index%2 else "ru"
            checked=validate_answers(s,PublicResponseCreate(language=language,answers=values,synthetic_acknowledged=True))
            row=SurveyResponse(id=fid(skey+f":answer:{index}"),survey_id=s.id,department=cases[casekey].department if casekey else None,answers=checked,language=language,is_generated_demo=False,submitted_at=at(age,index+1))
            if invitation:invitation.completed_at=row.submitted_at
            database.add(row);database.flush();answers[(skey,index)]=row;return row
        for stage in (1,2):
            for i in range(6):
                good=stage==2
                text=ONBOARDING_TEXT[i][i%2] if not good else ("Доступы теперь готовы; хочу сохранить короткую встречу с наставником." if i%2==0 else "Қолжетімділіктер енді дайын; тәлімгермен қысқа кездесуді сақтағым келеді.")
                answer(f"onboarding-{stage}",i,{"week1-access":(["not_ready","partial","not_ready","ready","ready","partial"] if not good else ["ready","partial","ready","ready","ready","partial"])[i],"week1-clarity":([2,3,2,4,3,2] if not good else [4,3,4,5,4,4])[i],"week1-help":["tools","tasks"] if not good else ["people"] if i%2 else ["none"],"week1-comment":text},28 if not good else 21,f"onboarding-case-{i}")
        answer("onboarding-live",0,{"month1-expectations":2,"month1-support":4,"month1-feedback":"planned","month1-comment":"Нужна встреча о приоритетах следующего месяца; наставник помогает."},1,"onboarding-case-0")
        invite("onboarding-live","onboarding-case-6")
        for stage,scores in [(1,[2,2,3,2,1,3,2,3,2,2]),(2,[3,3,4,3,2,4,3,4,3,3]),(3,[3,4,3,2])]:
            skey=f"pulse-{stage}" if stage<3 else "pulse-live"
            for i,score in enumerate(scores):
                marks=["priorities","meetings"] if i<(8 if stage==1 else 5 if stage==2 else 2) else ["capacity"] if i%2 else ["none"]
                text=("Хочется единый список приоритетов и меньше встреч." if i%2==0 else "Ортақ басымдықтар тізімі және жиналыстарды азайту қажет.") if "priorities" in marks else ("В работе стало понятнее, но объём задач стоит обсудить." if i%2==0 else "Жұмыс түсініктірек болды, бірақ міндеттер көлемін талқылау қажет.")
                answer(skey,i,{"workload-manageable":score,"workload-barriers":marks,"workload-change":text},35 if stage==1 else 14 if stage==2 else 1)
        factors=[["growth"],["personal"],["growth","personal"],["growth","pay"],["workload","management"],["personal"]]
        for i in range(6):
            stage=1 if i<3 else 2
            answer(f"exit-{stage}",i,{"exit-factors":factors[i],"exit-main":factors[i][0],"exit-explain":EXIT_TEXT[i][i%2],"exit-improve":("Сделать понятнее обсуждение развития и ожиданий." if i%2==0 else "Даму мен күтілетін нәтижелерді талқылауды айқындау.")},60 if stage==1 else 14,f"exit-case-{i}")
        invite("exit-live","exit-case-6")
        def review(skey,title,description,indices,question_id):
            s=surveys[skey];snapshot=calculate_analysis(s,database,visible_sources=True)
            theme=ManualTheme(id="showcase-theme",title=title,description=description,sources=[{"response_id":answers[(skey,i)].id,"question_id":question_id} for i in indices])
            version=AnalysisVersion(id=fid(skey+":review"),survey_id=s.id,revision=1,created_by_id=user.id,created_at=s.closed_at,summary="Подготовленный ручной пример HR. "+description,themes=checked_themes([theme],snapshot),snapshot=snapshot)
            database.add(version);database.flush();versions[skey]=version
        review("onboarding-1","Подготовка доступов","В нескольких комментариях названы задержки доступов и нехватка инструкции. Проверить подготовку до первого дня.",[0,2,5],"week1-comment")
        review("onboarding-2","Поддержка после старта","В повторных ответах отмечена готовность доступов. Это наблюдение не доказывает эффект конкретной меры.",[0,2,3,4],"week1-comment")
        review("pulse-1","Приоритеты и встречи","В ответах встречается просьба о едином списке задач. Обсудить процесс приоритезации.",[0,1,2],"workload-change")
        review("pulse-2","Нагрузка и дальнейшая проверка","Среднее изменилось между волнами; состав участников неизвестен. Проверить новые ответы и не приписывать изменение действию.",[0,1],"workload-change")
        review("exit-2","Карьерный маршрут и организация работы","Случаи различаются. Обсудить прозрачность развития и рабочие процессы, сохраняя отдельные личные обстоятельства.",[3,4],"exit-explain")
        def action(key,skey,description,status,due,source_kind="theme",response_index=None,effect="not_assessed",observed="",cancel=""):
            s=surveys[skey]
            source_fields={"survey_id":s.id,"source_kind":source_kind}
            if source_kind=="theme":source_fields.update(analysis_version_id=versions[skey].id,theme_id="showcase-theme")
            if source_kind=="response":source_fields["response_id"]=answers[(skey,response_index)].id
            fields=ActionFields(description=description,owner="Демо — HR и руководитель направления",due_date=anchor+timedelta(days=due),status=status,expected_result="Проверить наблюдение по следующей обратной связи, без автоматического вывода о причине изменений.",effect_state=effect,observed_result=observed,cancellation_note=cancel)
            initial=ActionCreate(request_id=UUID(fid(key)),**source_fields,**{**fields.model_dump(),"status":"planned","effect_state":"not_assessed","observed_result":"","cancellation_note":""})
            snapshot,case_id=check_source(initial,s,database)
            row=HRAction(id=fid(key),survey_id=s.id,source_kind=source_kind,response_id=initial.response_id,case_id=case_id,analysis_version_id=initial.analysis_version_id,theme_id=initial.theme_id,source_snapshot=snapshot,created_by_id=user.id,create_hash=command_hash(initial),revision=1)
            update_fields(row,initial,context);row.created_at=at(1,10) if source_kind=="response" else at(10);row.updated_at=row.created_at
            database.add(row);database.flush()
            database.add(ActionEvent(id=fid(key+":created"),action_id=row.id,revision=1,actor_id=user.id,kind="created",snapshot=action_snapshot(row),created_at=row.created_at))
            if status!="planned" or effect!="not_assessed":
                update_fields(row,fields,context);row.revision=2;row.updated_at=at(1)
                if status=="completed":row.completed_at=at(1)
                database.add(ActionEvent(id=fid(key+":updated"),action_id=row.id,revision=2,actor_id=user.id,kind="updated",snapshot=action_snapshot(row),created_at=at(1)))
            s.actions_revision+=row.revision;s.actions_updated_at=row.updated_at;actions[key]=row
        action("early-help","onboarding-2","Обсудить ожидания от следующего месяца","planned",3,source_kind="survey")
        action("access-ready","onboarding-1","Проверять доступы перед первым рабочим днём","completed",-8,effect="observed",observed="В повторной проверке 4 из 6 ответов отмечают полную готовность доступов. Это не доказывает причинный эффект меры.")
        action("priorities","pulse-1","Согласовать единый список приоритетов команды","in_progress",-2)
        action("career-path","exit-2","Обсудить прозрачные карьерные маршруты","planned",7)
        action("quiet-hours","pulse-2","Проверить формат часов без встреч","completed",-1)
        action("old-meeting","pulse-1","Провести отдельную встречу по каждому комментарию","cancelled",-3,cancel="Заменено общим обсуждением процесса; исходная история сохранена.")
        manifest={"company_ru":"Керуен Лаб — вымышленная компания","company_kk":"Керуен Лаб — ойдан шығарылған компания","context_headcount":72,"surveys":{k:s.id for k,s in surveys.items()},"cases":{k:c.id for k,c in cases.items()},"actions":{k:a.id for k,a in actions.items()},"initial_counts":{"surveys":10,"cases":14,"responses":43,"actions":6,"manual_versions":5},"routes":{"adaptation":f"/cases/{cases['onboarding-case-0'].id}","pulse":f"/surveys/{surveys['pulse-2'].id}/overview#series-history","exit":f"/surveys/{surveys['exit-2'].id}/results","early_response":f"/actions/{actions['early-help'].id}","effect":f"/actions/{actions['access-ready'].id}","pending_effect":f"/actions/{actions['quiet-hours'].id}"}}
        manifest = install_directory(database,user,anchor,manifest)
        database.add(DemoDataset(id=DATASET_ID,version=2,anchor_date=anchor,installed_by_id=user.id,manifest=manifest))
        database.commit()
        return {"created":True,**manifest,"anchor_date":anchor.isoformat()}
    except Exception:
        database.rollback()
        raise
