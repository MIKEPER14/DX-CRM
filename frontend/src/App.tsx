import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router";
import { AppShell } from "@/components/layout/AppShell";
import { ModuleGate } from "@/components/ModuleGate";
import { Spinner } from "@/components/ui";
import { useSession } from "@/state/session";
import LoginPage, { ForgotPasswordPage, ResetPasswordPage } from "@/pages/Login";
import MfaRequiredPage from "@/pages/MfaRequired";
const DashboardPage = lazy(() => import("@/pages/Dashboard"));
const LeadsPage = lazy(() => import("@/pages/Leads"));
const ContactsPage = lazy(() => import("@/pages/Contacts"));
const CompaniesPage = lazy(() => import("@/pages/Companies"));
const CustomFieldsPage = lazy(() => import("@/pages/admin/CustomFields"));
const PipelinePage = lazy(() => import("@/pages/Pipeline"));
const OpportunitiesPage = lazy(() => import("@/pages/Opportunities"));
const WebhooksPage = lazy(() => import("@/pages/Webhooks"));
const IntegrationsPage = lazy(() => import("@/pages/Integrations"));
const ClientsPage = lazy(() => import("@/pages/admin/Clients"));
const UsersPage = lazy(() => import("@/pages/admin/Users"));
const AuditPage = lazy(() => import("@/pages/admin/Audit"));
const SecurityPage = lazy(() => import("@/pages/admin/Security"));
const PrivacyPage = lazy(() => import("@/pages/admin/Privacy"));
const SystemPage = lazy(() => import("@/pages/admin/System"));
const PermissionsPage = lazy(() => import("@/pages/admin/Permissions"));
const SettingsPage = lazy(() => import("@/pages/Settings"));
const RafaelPage = lazy(() => import("@/pages/Rafael"));
const InboxPage = lazy(() => import("@/pages/Inbox"));
const ChannelsPage = lazy(() => import("@/pages/Channels"));
const CommunicationsHistoryPage = lazy(() => import("@/pages/CommunicationsHistory"));
const PlannedPage = lazy(() => import("@/pages/Planned"));
const WorkflowsPage = lazy(() => import("@/pages/Workflows"));
const WorkflowEditorPage = lazy(() => import("@/pages/WorkflowEditor"));
const FollowUpsPage = lazy(() => import("@/pages/FollowUps"));
const NotificationsPage = lazy(() => import("@/pages/Notifications"));
const ReportSchedulesPage = lazy(() => import("@/pages/bi/ReportSchedules"));
const NewslettersPage = lazy(() => import("@/pages/Newsletters"));
const InfinityPage = lazy(() => import("@/pages/InfinityResponse"));
const ProposalsPage = lazy(() => import("@/pages/Proposals"));
const FormsPage = lazy(() => import("@/pages/Forms"));
const TrackingPage = lazy(() => import("@/pages/Tracking"));
const ConversionsPage = lazy(() => import("@/pages/Conversions"));
const TasksPage = lazy(() => import("@/pages/Tasks"));
const CalendarPage = lazy(() => import("@/pages/Calendar"));
const SalesPage = lazy(() => import("@/pages/Sales"));
const ReportsPage = lazy(() => import("@/pages/bi/Reports"));
const GoalsPage = lazy(() => import("@/pages/bi/Goals"));
const ComparePage = lazy(() => import("@/pages/bi/Compare"));
const ProfitabilityPage = lazy(() => import("@/pages/bi/Profitability"));
const AssistantPage = lazy(() => import("@/pages/ai/Assistant"));
const KnowledgePage = lazy(() => import("@/pages/ai/Knowledge"));
const LeadScoringPage = lazy(() => import("@/pages/ai/LeadScoring"));
const InsightsPage = lazy(() => import("@/pages/ai/Insights"));
const KpiMonitorsPage = lazy(() => import("@/pages/ai/KpiMonitors"));
const AgentsPage = lazy(() => import("@/pages/ai/Agents"));
const mk = (name: keyof typeof import("@/pages/Marketing")) => lazy(() => import("@/pages/Marketing").then((m) => ({ default: m[name] })));
const MarketingOverviewPage = mk("MarketingOverviewPage");
const AnalyticsPage = mk("AnalyticsPage");
const GoogleAdsPage = mk("GoogleAdsPage");
const MetaAdsPage = mk("MetaAdsPage");
const SearchConsolePage = mk("SearchConsolePage");
const BusinessProfilePage = mk("BusinessProfilePage");
const SocialPage = mk("SocialPage");

export default function App() {
  const { me, loading } = useSession();
  if (loading)
    return (
      <div className="flex h-full items-center justify-center">
        <Spinner className="h-8 w-8" />
      </div>
    );
  if (!me)
    return (
      <Routes>
        <Route path="/recuperar-palavra-passe" element={<ForgotPasswordPage />} />
        <Route path="/redefinir-palavra-passe" element={<ResetPasswordPage />} />
        <Route path="*" element={<LoginPage />} />
      </Routes>
    );
  if (me.mfa_setup_required) return <MfaRequiredPage />;
  return (
    <AppShell>
      <Suspense fallback={<Spinner />}>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/leads" element={<LeadsPage />} />
        <Route path="/contactos" element={<ContactsPage />} />
        <Route path="/empresas" element={<CompaniesPage />} />
        <Route path="/admin/campos" element={<CustomFieldsPage />} />
        <Route path="/funil" element={<PipelinePage />} />
        <Route path="/oportunidades" element={<OpportunitiesPage />} />
        <Route path="/propostas" element={<ModuleGate module="propostas"><ProposalsPage /></ModuleGate>} />
        <Route path="/vendas" element={<ModuleGate module="propostas"><SalesPage /></ModuleGate>} />
        <Route path="/tarefas" element={<ModuleGate module="tarefas"><TasksPage /></ModuleGate>} />
        <Route path="/calendario" element={<ModuleGate module="tarefas"><CalendarPage /></ModuleGate>} />
        <Route path="/relatorios" element={<ModuleGate module="relatorios"><ReportsPage /></ModuleGate>} />
        <Route path="/relatorios-agendados" element={<ModuleGate module="relatorios"><ReportSchedulesPage /></ModuleGate>} />
        <Route path="/workflows" element={<ModuleGate module="automacoes"><WorkflowsPage /></ModuleGate>} />
        <Route path="/workflows/:id" element={<ModuleGate module="automacoes"><WorkflowEditorPage /></ModuleGate>} />
        <Route path="/follow-ups" element={<ModuleGate module="automacoes"><FollowUpsPage /></ModuleGate>} />
        <Route path="/notificacoes" element={<NotificationsPage />} />
        <Route path="/objetivos" element={<ModuleGate module="relatorios"><GoalsPage /></ModuleGate>} />
        <Route path="/comparacao" element={<ModuleGate module="relatorios"><ComparePage /></ModuleGate>} />
        <Route path="/rentabilidade" element={<ModuleGate module="relatorios"><ProfitabilityPage /></ModuleGate>} />
        <Route path="/caixa-entrada" element={<ModuleGate module="comunicacoes"><InboxPage /></ModuleGate>} />
        <Route path="/caixa-entrada/:canal" element={<ModuleGate module="comunicacoes"><InboxPage /></ModuleGate>} />
        <Route path="/historico-comunicacoes" element={<ModuleGate module="comunicacoes"><CommunicationsHistoryPage /></ModuleGate>} />
        <Route path="/canais" element={<ModuleGate module="comunicacoes"><ChannelsPage /></ModuleGate>} />
        <Route path="/webhooks" element={<ModuleGate module="captacao"><WebhooksPage /></ModuleGate>} />
        <Route path="/formularios" element={<ModuleGate module="captacao"><FormsPage /></ModuleGate>} />
        <Route path="/tracking" element={<ModuleGate module="captacao"><TrackingPage /></ModuleGate>} />
        <Route path="/conversoes" element={<ModuleGate module="conversoes"><ConversionsPage /></ModuleGate>} />
        <Route path="/rafael" element={<ModuleGate module="agentes"><RafaelPage /></ModuleGate>} />
        <Route path="/agentes" element={<ModuleGate module="agentes"><AgentsPage /></ModuleGate>} />
        <Route path="/ia/assistente" element={<ModuleGate module="ia"><AssistantPage /></ModuleGate>} />
        <Route path="/base-conhecimento" element={<ModuleGate module="ia"><KnowledgePage /></ModuleGate>} />
        <Route path="/lead-scoring" element={<ModuleGate module="ia"><LeadScoringPage /></ModuleGate>} />
        <Route path="/insights" element={<ModuleGate module="ia"><InsightsPage /></ModuleGate>} />
        <Route path="/kpi" element={<ModuleGate module="relatorios"><KpiMonitorsPage /></ModuleGate>} />
        <Route path="/integracoes" element={<IntegrationsPage />} />
        <Route path="/marketing" element={<ModuleGate module="marketing"><MarketingOverviewPage /></ModuleGate>} />
        <Route path="/marketing/google-analytics" element={<ModuleGate module="marketing"><AnalyticsPage /></ModuleGate>} />
        <Route path="/marketing/google-ads" element={<ModuleGate module="marketing"><GoogleAdsPage /></ModuleGate>} />
        <Route path="/marketing/meta-ads" element={<ModuleGate module="marketing"><MetaAdsPage /></ModuleGate>} />
        <Route path="/marketing/search-console" element={<ModuleGate module="marketing"><SearchConsolePage /></ModuleGate>} />
        <Route path="/marketing/google-business" element={<ModuleGate module="marketing"><BusinessProfilePage /></ModuleGate>} />
        <Route path="/marketing/redes-sociais" element={<ModuleGate module="marketing"><SocialPage /></ModuleGate>} />
        <Route path="/admin/clientes" element={<ClientsPage />} />
        <Route path="/admin/utilizadores" element={<UsersPage />} />
        <Route path="/admin/auditoria" element={<AuditPage />} />
        <Route path="/admin/seguranca" element={<SecurityPage />} />
        <Route path="/admin/privacidade" element={<PrivacyPage />} />
        <Route path="/admin/sistema" element={<SystemPage />} />
        <Route path="/admin/permissoes" element={<PermissionsPage />} />
        <Route path="/configuracoes" element={<SettingsPage />} />
        <Route path="/newsletters" element={<ModuleGate module="newsletters"><NewslettersPage /></ModuleGate>} />
        <Route path="/infinity-response" element={<ModuleGate module="infinity"><InfinityPage /></ModuleGate>} />
        <Route path="/m/:module" element={<PlannedPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      </Suspense>
    </AppShell>
  );
}
