import {
  Activity,
  BarChart3,
  Bell,
  Bot,
  Briefcase,
  Camera,
  Building2,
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
  Mail,
  Megaphone,
  MessageCircle,
  MessageSquareText,
  MessagesSquare,
  MousePointerClick,
  Plug,
  Radio,
  Repeat,
  Search,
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
      { label: "Centro de notificações", to: "/m/notificacoes", icon: Bell, phase: 8 },
      { label: "Calendário", to: "/calendario", icon: CalendarDays },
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
      { label: "Propostas", to: "/propostas", icon: FileText },
      { label: "Vendas", to: "/vendas", icon: ShoppingCart },
      { label: "Tarefas", to: "/tarefas", icon: CheckSquare },
    ],
  },
  {
    title: "Comunicações",
    items: [
      { label: "Caixa de Entrada", to: "/caixa-entrada", icon: Inbox, end: true },
      { label: "WhatsApp", to: "/caixa-entrada/whatsapp", icon: MessageCircle },
      { label: "Email", to: "/caixa-entrada/email", icon: Mail },
      { label: "Facebook Messenger", to: "/caixa-entrada/messenger", icon: MessagesSquare },
      { label: "Instagram", to: "/caixa-entrada/instagram", icon: Camera },
      { label: "Chat do website", to: "/caixa-entrada/chat", icon: MessageSquareText },
      { label: "Histórico de Comunicações", to: "/historico-comunicacoes", icon: Activity },
      { label: "Canais", to: "/canais", icon: Radio, adminOnly: true },
    ],
  },
  {
    title: "Marketing digital",
    items: [
      { label: "Formulários", to: "/formularios", icon: ClipboardList, adminOnly: true },
      { label: "Tracking e UTMs", to: "/tracking", icon: MousePointerClick, adminOnly: true },
      { label: "Conversões offline", to: "/conversoes", icon: Repeat, adminOnly: true },
      { label: "Marketing Overview", to: "/marketing", icon: Megaphone },
      { label: "Google Analytics", to: "/marketing/google-analytics", icon: BarChart3 },
      { label: "Google Ads", to: "/marketing/google-ads", icon: Target },
      { label: "Meta Ads", to: "/marketing/meta-ads", icon: Target },
      { label: "Search Console e SEO", to: "/marketing/search-console", icon: Search },
      { label: "Google Business Profile", to: "/marketing/google-business", icon: Star },
      { label: "Facebook e Instagram", to: "/marketing/redes-sociais", icon: Globe },
      { label: "Newsletters", to: "/m/newsletters", icon: Mail, phase: 7 },
    ],
  },
  {
    title: "Inteligência Artificial",
    items: [
      { label: "Rafael IA", to: "/rafael", icon: Bot },
      { label: "Agentes Virtuais", to: "/m/agentes", icon: Bot, phase: 9 },
      { label: "Base de Conhecimento", to: "/m/base-conhecimento", icon: FileText, phase: 9 },
      { label: "Lead Scoring", to: "/m/lead-scoring", icon: Gauge, phase: 9 },
      { label: "Insights de IA", to: "/m/insights", icon: Sparkles, phase: 9 },
    ],
  },
  {
    title: "Automações",
    items: [
      { label: "Webhooks", to: "/webhooks", icon: Webhook, adminOnly: true },
      { label: "Workflows", to: "/m/workflows", icon: Workflow, phase: 8 },
      { label: "Follow-ups", to: "/m/follow-ups", icon: ListChecks, phase: 8 },
    ],
  },
  {
    title: "Business Intelligence",
    items: [
      { label: "Relatórios", to: "/relatorios", icon: FileText },
      { label: "Comparação de períodos", to: "/comparacao", icon: GitCompare },
      { label: "Objetivos", to: "/objetivos", icon: Target },
      { label: "Rentabilidade", to: "/rentabilidade", icon: Coins },
      { label: "Monitorização de KPI", to: "/m/kpi", icon: TrendingUp, phase: 9 },
    ],
  },
  {
    title: "Administração",
    items: [
      { label: "Clientes", to: "/admin/clientes", icon: Building2, adminOnly: true },
      { label: "Utilizadores", to: "/admin/utilizadores", icon: Users, adminOnly: true },
      { label: "Integrações", to: "/integracoes", icon: Plug },
      { label: "Auditoria e Segurança", to: "/admin/auditoria", icon: ShieldCheck, adminOnly: true },
      { label: "Configurações", to: "/configuracoes", icon: Cog },
      { label: "Permissões", to: "/m/permissoes", icon: KeyRound, phase: 10 },
      { label: "Campos personalizados", to: "/admin/campos", icon: Link2 },
    ],
  },
];

export const PLANNED: Record<string, { label: string; phase: number }> = Object.fromEntries(
  NAV.flatMap((s) => s.items)
    .filter((i) => i.phase)
    .map((i) => [i.to.replace("/m/", ""), { label: i.label, phase: i.phase! }]),
);
