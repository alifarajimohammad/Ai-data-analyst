export type Intent = {
  method?: string;
  scope?: string;
  kpis?: string[];
  places?: string[];
  date_from?: string;
  date_to?: string;
  shape?: string;
  chart?: boolean;
  output_unit?: string;
  follow_up?: boolean;
  compare?: boolean;
};

export type Insight = {
  mode: "analyst" | "inventory" | "ranking";
  llm_used: boolean;
  verified: boolean;
  unverified: string[];
  headline: string;
  findings: string[];
  interpretation: string;
  next_steps: string[];
  tiles: Array<{ label: string; value: number | string; unit?: string }>;
  chart?:
    | { type: "vendor_mix"; group_by: string; unit: string; rows: Array<{ group: string; vendor: string; value: number }> }
    | { type: "ranking"; entity: string; unit: string; rows: Array<{ label: string; vendor: string; value: number; detail?: string }> };
  understanding: string;
  assumptions: string[];
  tables: Array<{ title: string; columns: string[]; column_labels?: Record<string, string>; rows: Record<string, unknown>[]; row_count: number }>;
  sql: Array<{ title: string; sql: string }>;
};

export type NetworkOverview = {
  as_of: string;
  totals: { cells: number; sectors_4g: number; provinces: number; vendors: string[] };
  technologies: Array<{ technology: string; cells: number; sectors: number; vendors: Record<string, number> }>;
  provinces: Array<{ name: string; name_fa: string; cells: number; vendors: Record<string, number>; technologies: Record<string, number> }>;
  catalog: { version: string; tables: number; metrics: number; usable_metrics: number; provinces: number };
};

export type AnswerMode = "quick" | "standard" | "deep";

export type KpiDefinition = {
  id: string;
  name: string;
  name_fa: string;
  abbr: string[];
  definition: string;
  formula: string;
  better: string;
  related: string[];
  score: number;
  columns: Array<{
    table: string; column: string; source: string; technology: string; vendor: string; grain: string;
    time_grain: string; operator: string; unit: string; aggregation: string; date_from: string; date_to: string;
  }>;
};

export type AnalysisResult = {
  mode?: AnswerMode;
  answer_id?: string;
  report: string;
  insight?: Insight | Record<string, never>;
  follow_ups?: string[];
  language: "en" | "fa";
  elapsed: number;
  intent: Intent;
  checks: string[];
  query_result: {
    sql?: string;
    columns?: string[];
    rows?: Record<string, unknown>[];
    row_count?: number;
    error?: string;
  };
  charts: Array<{
    url: string;
    chart_type: string;
    title: string;
    description: string;
    series?: string[];
    columns?: string[];
    rows?: Record<string, unknown>[];
    colors?: Record<string, string>;
  }>;
  clarification: {
    question: string;
    options: Array<{ label: string; value: string }>;
  } | null;
  excel_url: string;
  errors: string[];
  failed: boolean;
  is_greeting: boolean;
};

export type HistoryEntry = {
  id: string;
  question: string;
  createdAt: string;
  result: AnalysisResult;
};

export type ConversationTurn = {
  id: string;
  question: string;
  result: AnalysisResult;
};
