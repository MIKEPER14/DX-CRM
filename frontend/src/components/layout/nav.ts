import {
  Activity,
  BarChart3,
  Bell,
  Bot,
  Briefcase,
  Camera,
  Building2,
  CalendarClock,
  CalendarDays,
  CheckSquare,
  ClipboardList,
  Cog,
  Columns3,
  Contact,
  FileText,
  Gauge,
  Globe,
  Inbox,
  KeyRound,
  LayoutDashboard,
  Link2,
  ListChecks,
  Lock,
  Mail,
  Megaphone,
  MessageCircle,
  MessageSquareText,
  MessagesSquare,
  MousePointerClick,
  Plug,
  Radio,
  Repeat,
  ScrollText,
  Search,
  Server,
  ShieldCheck,
  ShoppingCart,
  Sparkles,
  Star,
  Target,
  GitCompare,
  Coins,
  TrendingUp,
  UserRound,
  Users,
  Webhook,
  Workflow,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  label: string;
  to: string;
  icon: LucideIcon;
  phase?: number; // definido = módulo ainda não disponível
  end?: boolean; // ativo só no caminho exato
  adminOnly?: boolean;
  superOnly?: boolean;
  module?: string; // módulo do plano comercial necessário (ver backend/app/services/modules.py)
}
export interface NavSection {
  title: string;
  items: NavItem[];
}

export const NAV: NavSection[] = [
  {
    title: "Visão geral",
    items: [
      { label: "Dashboard", to: "/", icon: LayoutDashboard },
      { label: "Centro de notificações", to: "/notificacoes", icon: Bell },
      { label: "Calendário", to: "/calendario", icon: CalendarDays, module: "tarefas" },
    ],
  },
  {
    title: "CRM",
    items: [
      { label: "Leads", to: "/leads", icon: UserRound },
      { label: "Contactos", to: "/contactos", icon: Contact },
      { label: "Empresas", to: "/empresas", icon: Building2 },
      { label: "Funil Comercial", to: "/funil", icon: Columns3 },
      { label: "Oportunidades", to: "/oportunidades", icon: Briefcase },
      { label: "Propostas", to: "/propostas", icon: FileText, module: "propostas" },
      { label: "Vendas", to: "/vendas", icon: ShoppingCart, module: "propostas" },
      { label: "Tarefas", to: "/tarefas", icon: CheckSquare, module: "tarefas" },
    ],
  },
  {
    title: "Comunicações",
    items: [
      { label: "Caixa de Entrada", to: "/caixa-entrada", icon: Inbox, end: true, module: "comunicacoes" },
      { label: "WhatsApp", to: "/caixa-entrada/whatsapp", icon: MessageCircle, module: "comunicacoes" },
      { label: "Email", to: "/caixa-entrada/email", icon: Mail, module: "comunicacoes" },
      { label: "Facebook Messenger", to: "/caixa-entrada/messenger", icon: MessagesSquare, module: "comunicacoes" },
      { label: "Instagram", to: "/caixa-entrada/instagram", icon: Camera, module: "comunicacoes" },
      { label: "Chat do website", to: "/caixa-entrada/chat", icon: MessageSquareText, module: "comunicacoes" },
      { label: "Histórico de Comunicações", to: "/historico-comunicacoes", icon: Activity, module: "comunicacoes" },
      { label: "Canais", to: "/canais", icon: Radio, adminOnly: true, module: "comunicacoes" },
    ],
  },
  {
    title: "Marketing digital",
    items: [
      { label: "Formulários", to: "/formularios", icon: ClipboardList, adminOnly: true, module: "captacao" },
      { label: "Tracking e UTMs", to: "/tracking", icon: MousePointerClick, adminOnly: true, module: "captacao" },
      { label: "Conversões offline", to: "/conversoes", icon: Repeat, adminOnly: true, module: "conversoes" },
      { label: "Marketing Overview", to: "/marketing", icon: Megaphone, module: "marketing" },
      { label: "Google Analytics", to: "/marketing/google-analytics", icon: BarChart3, module: "marketing" },
      { label: "Google Ads", to: "/marketing/google-ads", icon: Target, module: "marketing" },
      { label: "Meta Ads", to: "/marketing/meta-ads", icon: Target, module: "marketing" },
      { label: "Search Console e SEO", to: "/marketing/search-console", icon: Search, module: "marketing" },
      { label: "Google Business Profile", to: "/marketing/google-business", icon: Star, module: "marketing" },
      { label: "Facebook e Instagram", to: "/marketing/redes-sociais", icon: Globe, module: "marketing" },
      { label: "Newsletters", to: "/newsletters", icon: Mail, module: "newsletters" },
    ],
  },
  {
    title: "Inteligência Artificial",
    items: [
      { label: "Assistente de IA", to: "/ia/assistente", icon: MessageSquareText, module: "ia" },
      { label: "Insights de IA", to: "/insights", icon: Sparkles, module: "ia" },
      { label: "Lead Scoring", to: "/lead-scoring", icon: Gauge, module: "ia" },
      { label: "Base de Conhecimento", to: "/base-conhecimento", icon: FileText, module: "ia" },
      { label: "Rafael IA", to: "/rafael", icon: Bot, module: "agentes" },
      { label: "Agentes Virtuais", to: "/agentes", icon: Bot, adminOnly: true, module: "agentes" },
    ],
  },
  {
    title: "Automações",
    items: [
      { label: "Webhooks", to: "/webhooks", icon: Webhook, adminOnly: true, module: "captacao" },
      { label: "Workflows", to: "/workflows", icon: Workflow, module: "automacoes" },
      { label: "Follow-ups", to: "/follow-ups", icon: ListChecks, module: "automacoes" },
    ],
  },
  {
    title: "Business Intelligence",
    items: [
      { label: "Relatórios", to: "/relatorios", icon: FileText, module: "relatorios" },
      { label: "Relatórios agendados", to: "/relatorios-agendados", icon: CalendarClock, module: "relatorios" },
      { label: "Comparação de períodos", to: "/comparacao", icon: GitCompare, module: "relatorios" },
      { label: "Objetivos", to: "/objetivos", icon: Target, module: "relatorios" },
      { label: "Rentabilidade", to: "/rentabilidade", icon: Coins, module: "relatorios" },
      { label: "Monitorização de KPI", to: "/kpi", icon: TrendingUp, module: "relatorios" },
    ],
  },
  {
    title: "Administração",
    items: [
      { label: "Clientes", to: "/admin/clientes", icon: Building2, adminOnly: true },
      { label: "Utilizadores", to: "/admin/utilizadores", icon: Users, adminOnly: true },
      { label: "Integrações", to: "/integracoes", icon: Plug },
      { label: "Infinity Response", to: "/infinity-response", icon: Repeat, adminOnly: true, module: "infinity" },
      { label: "Permissões", to: "/admin/permissoes", icon: KeyRound, adminOnly: true },
      { label: "Segurança", to: "/admin/seguranca", icon: ShieldCheck, adminOnly: true },
      { label: "Privacidade e RGPD", to: "/admin/privacidade", icon: Lock, adminOnly: true },
      { label: "Auditoria", to: "/admin/auditoria", icon: ScrollText, adminOnly: true },
      { label: "Monitorização do sistema", to: "/admin/sistema", icon: Server, superOnly: true },
      { label: "Configurações", to: "/configuracoes", icon: Cog },
      { label: "Campos personalizados", to: "/admin/campos", icon: Link2 },
    ],
  },
];

export const PLANNED: Record<string, { label: string; phase: number }> = Object.fromEntries(
  NAV.flatMap((s) => s.items)
    .filter((i) => i.phase)
    .map((i) => [i.to.replace("/m/", ""), { label: i.label, phase: i.phase! }]),
);
