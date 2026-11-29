from datetime import UTC, datetime, time, timedelta

from hr_platform.cases.models import SurveyInvitation
from hr_platform.employees.models import Employee
from hr_platform.surveys.catalog import TEMPLATE_CATALOG
from hr_platform.surveys.models import Survey, SurveyResponse

DEPARTMENTS = ("Продажи", "Разработка", "Поддержка", "Маркетинг", "Операции", "HR")
NAMES = (
    "Алия",
    "Ерлан",
    "Данияр",
    "Мадина",
    "Асет",
    "Сауле",
    "Арман",
    "Айдана",
    "Руслан",
    "Амина",
    "Тимур",
    "Динара",
)
FAMILIES = ("Асан", "Серик", "Иман", "Омар", "Карим", "Бек")
POSITIONS = (
    "Менеджер по продажам",
    "Разработчик",
    "Специалист поддержки",
    "Маркетолог",
    "Координатор",
    "Специалист по персоналу",
)


def directory_rows(anchor):
    for i, department in enumerate(DEPARTMENTS):
        for j, name in enumerate(NAMES):
            surname = FAMILIES[i] + ("ова" if j in (0, 3, 5, 7, 9, 11) else "ов")
            yield dict(
                full_name=f"{name} {surname}",
                email=f"demo.{i + 1}.{j + 1}@keruen.example.test",
                department=department,
                position=POSITIONS[i],
                hire_date=anchor - timedelta(days=(7 if j == 0 else 30 if j == 1 else 150 + j * 20 + i)),
                status="offboarding" if j == 11 and i < 3 else "active",
            )


def install_directory(db, user, anchor, manifest):
    from .showcase import fid

    for row in directory_rows(anchor):
        db.add(Employee(**row, exit_event=fid(row["email"]) if row["status"] == "offboarding" else None))
    month = anchor.replace(day=1)
    count = 0
    for age in range(4):
        stamp = datetime.combine(month, time.min, UTC)
        questions = [q.model_dump(mode="json") for q in TEMPLATE_CATALOG["pulse_workload"].questions]
        survey = Survey(
            id=fid(f"history:{month}"),
            status="closed",
            scenario="pulse",
            collection_kind="common",
            title=f"Пульс команды · {month:%m.%Y}",
            questions=questions,
            published_questions=questions,
            created_by_id=user.id,
            published_at=stamp,
            closed_at=min(stamp + timedelta(hours=20), datetime.now(UTC)),
        )
        db.add(survey)
        db.flush()
        for i, name in enumerate(DEPARTMENTS):
            received = 3 if i == 5 else 6 if i == 2 and age == 0 else 10
            for j in range(12):
                db.add(
                    SurveyInvitation(
                        survey_id=survey.id,
                        department=name,
                        issued_at=stamp,
                        completed_at=stamp if j < received else None,
                    )
                )
                if j >= received:
                    continue
                low = i == 2 and age == 0
                value = 2 if low else 3 + (j + i + age) % 3
                db.add(
                    SurveyResponse(
                        survey_id=survey.id,
                        department=name,
                        language="ru",
                        answers={
                            "workload-manageable": value,
                            "workload-barriers": ["capacity"] if low else ["none"],
                            "workload-change": "Участились переработки."
                            if low
                            else "План на неделю понятен.",
                        },
                        submitted_at=stamp,
                    )
                )
                count += 1
        month = (month - timedelta(days=1)).replace(day=1)
    counts = {
        **manifest["initial_counts"],
        "employees": 72,
        "responses": manifest["initial_counts"]["responses"] + count,
        "surveys": 14,
    }
    return {
        **manifest,
        "initial_counts": counts,
        "routes": {**manifest["routes"], "early_response": "/actions/" + fid("early-help")},
    }
