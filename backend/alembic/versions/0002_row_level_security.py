"""Row Level Security: isolamento multiempresa na base de dados.

A aplicação liga-se com uma role sem BYPASSRLS. Em cada transação define:
- app.tenant_ids  -> array de empresas autorizadas ('{uuid,uuid}')
- app.bypass_rls  -> 'on' apenas para operações internas controladas

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TENANT_TABLES = [
    "contacts",
    "pipelines",
    "stages",
    "opportunities",
    "leads",
    "activities",
    "webhooks",
    "webhook_events",
    "marketing_metrics",
    "user_tenant_access",
    "users",
    "audit_log",
]


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION dx_tenant_ok(t uuid) RETURNS boolean
        LANGUAGE sql STABLE AS $$
          SELECT coalesce(current_setting('app.bypass_rls', true), 'off') = 'on'
              OR (t IS NOT NULL AND t = ANY (
                    coalesce(nullif(current_setting('app.tenant_ids', true), ''), '{}')::uuid[]))
        $$;
        """
    )
    for table in TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING (dx_tenant_ok(tenant_id)) WITH CHECK (dx_tenant_ok(tenant_id))"
        )
    op.execute("ALTER TABLE tenants ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY tenant_isolation ON tenants USING (dx_tenant_ok(id)) WITH CHECK (dx_tenant_ok(id))")


def downgrade() -> None:
    for table in TENANT_TABLES + ["tenants"]:
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION IF EXISTS dx_tenant_ok(uuid)")
