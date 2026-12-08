"""Create the Wickport database schema."""

import sqlalchemy as sa
from alembic import op

revision = "wickport_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "models",
        sa.Column("alias", sa.String(length=100), nullable=False),
        sa.Column("ollama_tag", sa.String(length=200), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("default_temperature", sa.Double(), nullable=False),
        sa.Column("max_context_tokens", sa.Integer(), nullable=False),
        sa.Column("max_output_tokens", sa.Integer(), nullable=False),
        sa.Column("default_context_tokens", sa.Integer(), nullable=False),
        sa.Column("default_output_tokens", sa.Integer(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "default_temperature >= 0 AND default_temperature <= 2",
            name=op.f("ck_models_temperature"),
        ),
        sa.CheckConstraint("max_context_tokens > 0", name=op.f("ck_models_positive_context")),
        sa.CheckConstraint("max_output_tokens > 0", name=op.f("ck_models_positive_output")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_models")),
        sa.UniqueConstraint("alias", name=op.f("uq_models_alias")),
    )
    op.create_table(
        "users",
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_table(
        "api_keys",
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("key_prefix", sa.String(length=16), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
        sa.Column("requests_per_minute", sa.Integer(), nullable=False),
        sa.Column("input_token_limit", sa.Integer(), nullable=True),
        sa.Column("output_token_limit", sa.Integer(), nullable=True),
        sa.Column("total_token_limit", sa.Integer(), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "input_token_limit IS NULL OR input_token_limit >= 0",
            name=op.f("ck_api_keys_input_limit"),
        ),
        sa.CheckConstraint(
            "output_token_limit IS NULL OR output_token_limit >= 0",
            name=op.f("ck_api_keys_output_limit"),
        ),
        sa.CheckConstraint("requests_per_minute > 0", name=op.f("ck_api_keys_positive_rate")),
        sa.CheckConstraint(
            "total_token_limit IS NULL OR total_token_limit >= 0",
            name=op.f("ck_api_keys_total_limit"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_api_keys_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_api_keys")),
        sa.UniqueConstraint("key_hash", name=op.f("uq_api_keys_key_hash")),
    )
    with op.batch_alter_table("api_keys", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_api_keys_user_id"), ["user_id"], unique=False)

    op.create_table(
        "inference_requests",
        sa.Column("api_key_id", sa.String(length=36), nullable=False),
        sa.Column("model_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("reserved_input_tokens", sa.Integer(), nullable=False),
        sa.Column("reserved_output_tokens", sa.Integer(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "status IN ('reserved','completed','failed','unknown')",
            name=op.f("ck_inference_requests_status"),
        ),
        sa.CheckConstraint(
            "input_tokens IS NULL OR input_tokens >= 0",
            name=op.f("ck_inference_requests_input_tokens"),
        ),
        sa.CheckConstraint(
            "output_tokens IS NULL OR output_tokens >= 0",
            name=op.f("ck_inference_requests_output_tokens"),
        ),
        sa.CheckConstraint(
            "reserved_input_tokens >= 0", name=op.f("ck_inference_requests_reserved_input")
        ),
        sa.CheckConstraint(
            "reserved_output_tokens >= 0", name=op.f("ck_inference_requests_reserved_output")
        ),
        sa.ForeignKeyConstraint(
            ["api_key_id"], ["api_keys.id"], name=op.f("fk_inference_requests_api_key_id_api_keys")
        ),
        sa.ForeignKeyConstraint(
            ["model_id"], ["models.id"], name=op.f("fk_inference_requests_model_id_models")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_inference_requests")),
    )
    with op.batch_alter_table("inference_requests", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_inference_requests_model_id"), ["model_id"], unique=False
        )
        batch_op.create_index("ix_requests_key_created", ["api_key_id", "created_at"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("inference_requests", schema=None) as batch_op:
        batch_op.drop_index("ix_requests_key_created")
        batch_op.drop_index(batch_op.f("ix_inference_requests_model_id"))

    op.drop_table("inference_requests")
    with op.batch_alter_table("api_keys", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_api_keys_user_id"))

    op.drop_table("api_keys")
    op.drop_table("users")
    op.drop_table("models")
