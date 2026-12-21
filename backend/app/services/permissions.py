"""Matriz de permissões por perfil, tal como é aplicada no servidor (`deps.admin`, `deps.writer`, RLS e regras de
`routers/admin.py`). É só descritiva: alterar esta lista não altera permissões. Usada na página «Permissões»."""
from ..models import Role

ROLE_LABELS = {
    Role.super_admin: "Super Administrador (DX)",
    Role.account_manager: "Gestor de Conta (DX)",
    Role.client_admin: "Administrador do Cliente",
    Role.sales: "Comercial",
    Role.viewer: "Consulta",
}

_ALL = set(Role)
_WRITE = {Role.super_admin, Role.account_manager, Role.client_admin, Role.sales}
_ADMIN = {Role.super_admin, Role.account_manager, Role.client_admin}
_SUPER = {Role.super_admin}

MATRIX: list[tuple[str, str, set[Role], str]] = [
    ("Dados", "Ver dados das empresas a que tem acesso", _ALL,
     "Isolamento por empresa garantido pela base de dados (RLS)."),
    ("Dados", "Ver todas as empresas", _SUPER, "O Gestor de Conta vê só os clientes que lhe foram atribuídos."),
    ("Comercial", "Criar e editar contactos, leads, oportunidades, tarefas, reuniões e propostas", _WRITE,
     "O perfil Consulta é só de leitura."),
    ("Comercial", "Ver só as oportunidades próprias ou sem responsável", {Role.sales},
     "Restrição aplicada aos comerciais no Kanban, nas listas e nas fichas."),
    ("Configuração", "Funis, campos personalizados, formulários, webhooks, canais e integrações", _ADMIN, ""),
    ("Configuração", "Automações, monitores de KPI, chaves dos agentes e políticas de retenção", _ADMIN, ""),
    ("Utilizadores", "Gerir utilizadores da própria empresa", _ADMIN,
     "O Administrador do Cliente não pode criar nem alterar utilizadores da Digital Xperience."),
    ("Utilizadores", "Terminar sessões, desbloquear contas e repor a 2FA de utilizadores", _ADMIN,
     "Com as mesmas regras da gestão de utilizadores."),
    ("RGPD", "Exportar e eliminar dados pessoais de um contacto", _ADMIN,
     "A eliminação exige confirmação escrita e fica registada."),
    ("Administração DX", "Criar empresas, definir plano e módulos contratados", _SUPER, ""),
    ("Administração DX", "Atribuir clientes a gestores de conta", _SUPER, ""),
    ("Administração DX", "Monitorização do sistema e dados de demonstração", _SUPER, ""),
]


def matrix() -> dict:
    return {
        "roles": [{"key": r.value, "label": label} for r, label in ROLE_LABELS.items()],
        "rows": [{"group": g, "label": label, "note": note, "roles": sorted(r.value for r in roles)}
                 for g, label, roles, note in MATRIX],
    }
