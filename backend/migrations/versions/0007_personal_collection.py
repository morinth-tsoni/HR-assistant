"""Preserve old common collections and add personal invitation generations."""
from alembic import op
import sqlalchemy as sa

revision = "0007_personal_collection"
down_revision = "0006_template_origin"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("surveys") as batch:
        batch.add_column(sa.Column("collection_kind", sa.String(16), nullable=False, server_default="common"))
        batch.add_column(sa.Column("participation_notice", sa.JSON(), nullable=True))
        batch.create_check_constraint("ck_survey_collection_kind", "collection_kind IN ('common', 'personal')")
    op.add_column("survey_invitations", sa.Column("link_revision", sa.Integer(), nullable=False, server_default="0"))
    table = sa.table("surveys", sa.column("status"), sa.column("participation_notice", sa.JSON()))
    op.execute(table.update().where(table.c.status != "draft").values(participation_notice={
        "kind": "common",
        "notice_ru": "Участие добровольное. Форма не запрашивает имя или учётную запись. Ответы сохраняются в платформе и доступны всем HR компании. Полная анонимность не гарантируется: она зависит от содержания ответов и журналов инфраструктуры. Общая ссылка допускает повторное прохождение. Используйте только вымышленные данные.",
        "notice_kk": "Қатысу ерікті. Нысан аты-жөніңізді немесе тіркелгіні сұрамайды. Жауаптар платформада сақталады және компанияның барлық HR маманына қолжетімді. Толық анонимдікке кепілдік берілмейді: ол жауап мазмұны мен инфрақұрылым журналдарына байланысты. Ортақ сілтемемен қайта жауап беруге болады. Тек ойдан шығарылған деректерді пайдаланыңыз.",
    }))


def downgrade() -> None:
    op.drop_column("survey_invitations", "link_revision")
    with op.batch_alter_table("surveys") as batch:
        batch.drop_constraint("ck_survey_collection_kind", type_="check")
        batch.drop_column("participation_notice")
        batch.drop_column("collection_kind")
