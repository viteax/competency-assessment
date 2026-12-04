from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.orm import Session, selectinload

from app import models, schemas
from app.services import app_settings
from app.services.common import code_key, get_or_404


def _finished_attempts(student_ids: list[int], test_id: int | None):
    """Условия «завершённые попытки этих студентов (по тесту test_id, если задан)»."""
    conditions = [
        models.Attempt.student_id.in_(student_ids),
        models.Attempt.finished_at.is_not(None),
    ]
    if test_id is not None:
        conditions.append(
            models.Attempt.assignment_id.in_(
                select(models.Assignment.id).where(models.Assignment.test_id == test_id)
            )
        )
    return conditions


def level_of(ratio: float, threshold: float) -> schemas.CompetencyLevel:
    """Границы 80% и 40% сдвигаются вместе с порогом «сформирована»: «хорошо развита» не бывает
    ниже порога, а «требует внимания» – выше него."""
    if ratio >= max(0.8, threshold):
        return "good"
    return "attention" if ratio < min(0.4, threshold) else "forming"


def _result(
    competency: models.Competency, correct: int, total: int, threshold: float
) -> schemas.CompetencyResult:
    ratio = correct / total
    return schemas.CompetencyResult(
        competency_id=competency.id,
        code=competency.code,
        name=competency.description,
        kind=competency.kind,
        correct=correct,
        total=total,
        ratio=round(ratio, 3),
        mastered=ratio >= threshold,
        level=level_of(ratio, threshold),
    )


def _results_by_student(
    session: Session, student_ids: list[int], test_id: int | None = None
) -> dict[int, list[schemas.CompetencyResult]]:
    """Доля верных ответов по каждой компетенции в завершённых попытках (всех или одного
    теста) – для всех переданных студентов одним запросом, а не запросом на каждого."""
    threshold = app_settings.mastery_threshold(session)
    stmt = (
        select(
            models.Attempt.student_id,
            models.Competency,
            func.sum(cast(models.AttemptAnswer.is_correct, Integer)),
            func.count(),
        )
        .join(models.Question, models.Question.competency_id == models.Competency.id)
        .join(models.AttemptAnswer, models.AttemptAnswer.question_id == models.Question.id)
        .join(models.Attempt, models.Attempt.id == models.AttemptAnswer.attempt_id)
        .where(*_finished_attempts(student_ids, test_id))
        .group_by(models.Attempt.student_id, models.Competency.id)
    )
    results: dict[int, list[schemas.CompetencyResult]] = {sid: [] for sid in student_ids}
    rows = sorted(session.execute(stmt), key=lambda row: code_key(row[1].code))
    for student_id, competency, correct, total in rows:
        results[student_id].append(_result(competency, correct, total, threshold))
    return results


def attempt_results(session: Session, attempt: models.Attempt) -> list[schemas.CompetencyResult]:
    """Разбор одной сданной попытки по компетенциям – для вывода студенту сразу после теста."""
    threshold = app_settings.mastery_threshold(session)
    counts: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    competencies: dict[int, models.Competency] = {}
    for answer in attempt.answers:
        competency = answer.question.competency
        competencies[competency.id] = competency
        counts[competency.id][0] += answer.is_correct
        counts[competency.id][1] += 1
    return [
        _result(competencies[cid], correct, total, threshold)
        for cid, (correct, total) in sorted(
            counts.items(), key=lambda kv: code_key(competencies[kv[0]].code)
        )
    ]


def _course(group: models.Group) -> str:
    semester = group.current_semester
    return f" · {(semester + 1) // 2} курс" if semester else ""


def group_legend(group: models.Group) -> str:
    return f"Группа {group.name}{_course(group)} · {group.direction.label}"


def student_legend(student: models.Student) -> list[str]:
    return [student.full_name, group_legend(student.group)]


def group_profile_legend(
    group: models.Group, passed: int, test: models.Test | None = None
) -> list[str]:
    legend = [group_legend(group)]
    if test is not None:
        legend.append(f"Тест: {test.title}")
    legend.append(f"Прошли тест: {passed} из {len(group.students)} студентов")
    return legend


def competency_results(session: Session, student_id: int) -> list[schemas.CompetencyResult]:
    return _results_by_student(session, [student_id])[student_id]


def student_report(session: Session, student_id: int) -> schemas.StudentCompetencyReport:
    student = get_or_404(session, models.Student, student_id)
    return schemas.StudentCompetencyReport(
        student_id=student.id,
        full_name=student.full_name,
        competencies=competency_results(session, student.id),
    )


def group_report(
    session: Session, group_id: int, test_id: int | None = None
) -> schemas.GroupCompetencyReport:
    group = get_or_404(session, models.Group, group_id)
    if test_id is not None:
        get_or_404(session, models.Test, test_id)
    students = sorted(group.students, key=lambda s: s.full_name)
    ids = [s.id for s in students]
    results = _results_by_student(session, ids, test_id)
    tested_at = dict(
        session.execute(
            select(models.Attempt.student_id, func.max(models.Attempt.finished_at))
            .where(*_finished_attempts(ids, test_id))
            .group_by(models.Attempt.student_id)
        ).all()
    )
    return schemas.GroupCompetencyReport(
        group_id=group.id,
        name=group.name,
        students=[
            schemas.StudentCompetencyReport(
                student_id=s.id,
                full_name=s.full_name,
                competencies=results[s.id],
                tested_at=tested_at.get(s.id),
            )
            for s in students
        ],
    )


@dataclass
class DirectionFunction:
    """ТФ и связанные с ней компетенции направления (у каждого направления связи свои)."""

    function: models.LaborFunction
    competencies: list[models.Competency]


def labor_functions(session: Session, direction_ids: Collection[int]) -> list[DirectionFunction]:
    """ТФ профстандартов, связанные с компетенциями направлений, по порядку кодов. ТФ, не
    связанная ни с одной их компетенцией, к этим направлениям не относится."""
    result = []
    for lf in session.scalars(
        select(models.LaborFunction)
        .join(models.GeneralLaborFunction)
        .join(models.ProfStandard)
        .order_by(models.ProfStandard.code, models.LaborFunction.code)
        .options(selectinload(models.LaborFunction.competencies))
    ):
        competencies = [c for c in lf.competencies if c.direction_id in direction_ids]
        if competencies:
            result.append(DirectionFunction(lf, competencies))
    return result


def directions_of(session: Session, student_ids: list[int]) -> set[int]:
    return set(
        session.scalars(
            select(models.Group.direction_id)
            .join(models.Student)
            .where(models.Student.id.in_(student_ids))
        )
    )


def labor_function_axes(
    functions: list[DirectionFunction], level: dict[int, float]
) -> list[schemas.ProfileAxis]:
    """Уровень ТФ – среднее уровней её проверенных компетенций (level: id компетенции → 0..1)."""
    axes = []
    for f in functions:
        measured = [level[c.id] for c in f.competencies if c.id in level]
        axes.append(
            schemas.ProfileAxis(
                code=f.function.code,
                name=f.function.name,
                value=round(sum(measured) / len(measured), 3) if measured else None,
                measured=len(measured),
                total=len(f.competencies),
            )
        )
    return axes


def profile(
    session: Session, student_ids: list[int], test_id: int | None = None
) -> schemas.Profile:
    """Данные для «розы ветров»: уровень по каждой компетенции и трудовой функции (0..1).

    Для группы уровень компетенции – среднее по студентам, у которых она проверялась.
    Уровень ТФ – среднее по связанным с ней проверенным компетенциям; ТФ, у которой не
    проверена ни одна компетенция, получает value = None («нет данных»).
    """
    results = _results_by_student(session, student_ids, test_id)
    ratios: dict[int, list[float]] = defaultdict(list)
    names: dict[int, tuple[str, str]] = {}
    for rows in results.values():
        for r in rows:
            ratios[r.competency_id].append(r.ratio)
    for c in session.scalars(select(models.Competency).where(models.Competency.id.in_(ratios))):
        names[c.id] = (c.code, c.description)
    level = {cid: sum(v) / len(v) for cid, v in ratios.items()}

    tf_axes = labor_function_axes(
        labor_functions(session, directions_of(session, student_ids)), level
    )
    return schemas.Profile(
        students=sum(bool(rows) for rows in results.values()),
        competencies=[
            schemas.ProfileAxis(
                code=names[cid][0],
                name=names[cid][1],
                value=round(level[cid], 3),
                measured=len(ratios[cid]),
                total=len(student_ids),
            )
            for cid in sorted(level, key=lambda cid: code_key(names[cid][0]))
        ],
        labor_functions=tf_axes,
    )


def labor_function_report(
    session: Session, student_id: int
) -> list[schemas.GeneralLaborFunctionResult]:
    """ПК → ОТФ: какие трудовые функции профстандарта закрывает студент.

    ТФ считается закрытой, если все связанные с ней компетенции направления студента
    сформированы. ОТФ закрыта, если закрыты все её ТФ. ТФ без связей с компетенциями
    направления в отчет не попадают, ОТФ без таких ТФ – тоже.
    """
    direction_id = get_or_404(session, models.Student, student_id).group.direction_id
    mastered = {r.competency_id for r in competency_results(session, student_id) if r.mastered}

    generals = session.scalars(
        select(models.GeneralLaborFunction)
        .join(models.ProfStandard)
        .order_by(models.ProfStandard.code, models.GeneralLaborFunction.code)
        .options(
            selectinload(models.GeneralLaborFunction.standard),
            selectinload(models.GeneralLaborFunction.functions).selectinload(
                models.LaborFunction.competencies
            ),
        )
    )
    report = []
    for general in generals:
        functions = []
        for lf in sorted(general.functions, key=lambda f: f.code):
            linked = [c for c in lf.competencies if c.direction_id == direction_id]
            if not linked:
                continue
            functions.append(
                schemas.LaborFunctionResult(
                    labor_function_id=lf.id,
                    code=lf.code,
                    name=lf.name,
                    competency_codes=sorted((c.code for c in linked), key=code_key),
                    covered={c.id for c in linked} <= mastered,
                )
            )
        if not functions:
            continue
        report.append(
            schemas.GeneralLaborFunctionResult(
                standard_code=general.standard.code,
                code=general.code,
                name=general.name,
                functions=functions,
                covered=bool(functions) and all(f.covered for f in functions),
            )
        )
    return report


def competency_glossary(session: Session, student_id: int) -> list[schemas.GlossaryCompetency]:
    """Все компетенции учебного плана студента с формулировками, индикаторами и ТФ – чтобы
    студент мог прочитать, что стоит за кодом в результатах."""
    direction_id = get_or_404(session, models.Student, student_id).group.direction_id
    competencies = session.scalars(
        select(models.Competency)
        .where(models.Competency.direction_id == direction_id)
        .options(
            selectinload(models.Competency.indicators),
            selectinload(models.Competency.labor_functions)
            .selectinload(models.LaborFunction.general_function)
            .selectinload(models.GeneralLaborFunction.standard),
        )
    )
    return [
        schemas.GlossaryCompetency(
            code=c.code,
            kind=c.kind,
            description=c.description,
            indicators=[
                f"{i.code} {i.description}"
                for i in sorted(c.indicators, key=lambda i: code_key(i.code))
            ],
            labor_functions=sorted(
                f"{f.general_function.standard.code} · {f.code} {f.name}" for f in c.labor_functions
            ),
        )
        for c in sorted(competencies, key=lambda c: code_key(c.code))
    ]
