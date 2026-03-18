"use client";

import { useProject } from "@/lib/project-context";
import { projectContext } from "@/lib/api";
import { useQuery, useMutation, useQueryClient, keepPreviousData } from "@tanstack/react-query";
import { useState, useEffect } from "react";
import {
  Save,
  Loader2,
  CheckCircle2,
  ShieldOff,
  ShieldAlert,
  TrendingUp,
  Trash2,
  Zap,
  Hash,
  MessageSquareQuote,
  Power,
  PowerOff,
} from "lucide-react";

const MAX_CONTEXT_CHARS = 2000;

function ProductContextEditor({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const [text, setText] = useState("");
  const [saved, setSaved] = useState(false);

  const { data: ctx, isLoading } = useQuery({
    queryKey: ["project-context", projectId],
    queryFn: () => projectContext.get(projectId),
    enabled: !!projectId,
  });

  useEffect(() => {
    if (ctx) {
      setText(ctx.product_description || "");
    }
  }, [ctx]);

  const save = useMutation({
    mutationFn: () => projectContext.update(projectId, { product_description: text }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["project-context", projectId] });
      setSaved(true);
      setTimeout(() => setSaved(false), 3000);
    },
  });

  const charsUsed = text.length;
  const isOverLimit = charsUsed > MAX_CONTEXT_CHARS;

  if (isLoading) {
    return (
      <div className="space-y-4 animate-pulse">
        <div className="h-[200px] w-full bg-gray-50 rounded-lg border border-dark-900/10" />
        <div className="h-9 w-32 bg-gray-100 rounded-lg" />
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        maxLength={MAX_CONTEXT_CHARS + 100}
        placeholder="Describe your product, expected behaviors, and anything the AI should know when analyzing session replays..."
        className={`w-full h-[200px] p-4 border rounded-lg bg-white text-sm font-sans text-dark-900 leading-relaxed resize-none focus:ring-2 focus:ring-sky-500 outline-none transition-all placeholder:text-dark-600/40 ${
          isOverLimit ? "border-red-400" : "border-dark-900/10"
        }`}
      />
      <div className="flex items-center justify-between">
        <p className={`text-xs font-mono ${isOverLimit ? "text-red-500" : "text-dark-600/50"}`}>
          {charsUsed.toLocaleString()} / {MAX_CONTEXT_CHARS.toLocaleString()} characters
        </p>
        <div className="flex items-center gap-3">
          {saved && (
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-green-600">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Saved
            </span>
          )}
          <button
            onClick={() => save.mutate()}
            disabled={save.isPending || isOverLimit}
            className="inline-flex items-center gap-2 px-4 py-2 bg-dark-900 text-white text-sm font-semibold rounded-lg hover:bg-dark-900/90 disabled:opacity-50 transition-colors"
          >
            {save.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
            Save
          </button>
        </div>
      </div>
    </div>
  );
}

const RULE_TYPE_CONFIG = {
  suppress: {
    label: "Suppress",
    icon: ShieldOff,
    color: "text-red-600",
    bg: "bg-red-50",
    borderColor: "border-red-200",
  },
  deprioritize: {
    label: "Deprioritize",
    icon: ShieldAlert,
    color: "text-orange-600",
    bg: "bg-orange-50",
    borderColor: "border-orange-200",
  },
  boost: {
    label: "Boost",
    icon: TrendingUp,
    color: "text-green-600",
    bg: "bg-green-50",
    borderColor: "border-green-200",
  },
} as const;

const FEEDBACK_LABELS: Record<string, string> = {
  false_positive: "False Positive",
  not_relevant: "Not Relevant",
  deleted: "Deleted",
  sent_to_linear: "Sent to Linear",
  resolved: "Resolved",
};

type RuleTab = "all" | "suppress" | "boost";

function FeedbackRulesList({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = useState<RuleTab>("all");

  const { data: rules, isLoading, isFetching } = useQuery({
    queryKey: ["feedback-rules", projectId],
    queryFn: () => projectContext.listRules(projectId),
    enabled: !!projectId,
    placeholderData: keepPreviousData,
  });

  const toggleRule = useMutation({
    mutationFn: ({ ruleId, active }: { ruleId: string; active: boolean }) =>
      projectContext.updateRule(projectId, ruleId, { active }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["feedback-rules", projectId] });
    },
  });

  const deleteRule = useMutation({
    mutationFn: (ruleId: string) => projectContext.deleteRule(projectId, ruleId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["feedback-rules", projectId] });
    },
  });

  if (isLoading) {
    return (
      <div className="space-y-3 animate-pulse">
        {[1, 2, 3].map((i) => (
          <div key={i} className="border border-dark-900/10 rounded-lg bg-gray-50 h-[80px]" />
        ))}
      </div>
    );
  }

  if (!rules || rules.length === 0) {
    return (
      <div className="border-2 border-dashed border-dark-900/10 rounded-lg p-8 text-center">
        <p className="text-sm text-dark-600/50">
          No learned rules yet. Rules are automatically created when you give feedback on issues.
        </p>
      </div>
    );
  }

  const suppressCount = rules.filter(
    (r: any) => (r.rule_type === "suppress" || r.rule_type === "deprioritize") && r.active
  ).length;
  const boostCount = rules.filter((r: any) => r.rule_type === "boost" && r.active).length;

  const filteredRules = rules.filter((r: any) => {
    if (activeTab === "all") return true;
    if (activeTab === "suppress") return r.rule_type === "suppress" || r.rule_type === "deprioritize";
    if (activeTab === "boost") return r.rule_type === "boost";
    return true;
  });

  const tabs: { key: RuleTab; label: string; count: number }[] = [
    { key: "all", label: "All", count: rules.length },
    { key: "suppress", label: "Suppress", count: suppressCount },
    { key: "boost", label: "Boost", count: boostCount },
  ];

  return (
    <div
      className={`space-y-4 transition-opacity duration-200 ${
        isFetching ? "opacity-50 pointer-events-none" : "opacity-100"
      }`}
    >
      <div className="flex items-center gap-1">
        {tabs.map((tab) => (
          <button
            key={tab.key}
            onClick={() => setActiveTab(tab.key)}
            className={`px-3 py-1.5 text-sm font-medium rounded-lg transition-colors ${
              activeTab === tab.key ? "bg-dark-900 text-white" : "text-dark-600 hover:bg-dark-900/5"
            }`}
          >
            {tab.label}
            <span
              className={`ml-1.5 text-xs ${activeTab === tab.key ? "text-white/70" : "text-dark-600/50"}`}
            >
              {tab.count}
            </span>
          </button>
        ))}
      </div>

      {filteredRules.length === 0 ? (
        <p className="text-sm text-dark-600/50 py-4 text-center">No {activeTab} rules.</p>
      ) : (
        <div className="space-y-2">
          {filteredRules.map((rule: any) => {
            const config =
              RULE_TYPE_CONFIG[rule.rule_type as keyof typeof RULE_TYPE_CONFIG] ||
              RULE_TYPE_CONFIG.suppress;
            const Icon = config.icon;

            return (
              <div
                key={rule.id}
                className={`border rounded-lg p-4 transition-all ${
                  rule.active
                    ? "border-dark-900/10 bg-white"
                    : "border-dark-900/10 bg-vanilla-100/50 opacity-60"
                }`}
              >
                <div className="flex items-start justify-between gap-4">
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span
                        className={`inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-mono font-bold rounded-lg border uppercase tracking-wider ${config.bg} ${config.color} ${config.borderColor}`}
                      >
                        <Icon className="h-3 w-3" />
                        {config.label}
                      </span>
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-mono font-semibold rounded-lg border border-dark-900/10 bg-vanilla-200 text-dark-900 uppercase tracking-wider">
                        <Hash className="h-2.5 w-2.5" />
                        {rule.signal}
                      </span>
                      <span className="text-[10px] font-mono text-dark-600/50">
                        via {FEEDBACK_LABELS[rule.source_feedback] || rule.source_feedback}
                      </span>
                    </div>
                    {rule.feedback_note && (
                      <div className="mt-2 flex items-start gap-2 text-xs text-dark-600">
                        <MessageSquareQuote className="h-3 w-3 mt-0.5 shrink-0 text-dark-600/40" />
                        <span>{rule.feedback_note}</span>
                      </div>
                    )}
                    <div className="flex items-center gap-3 mt-2">
                      <span className="text-[10px] font-mono text-dark-600/50">
                        <Zap className="h-2.5 w-2.5 inline -mt-0.5" /> {rule.match_count} matches
                      </span>
                    </div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      onClick={() => toggleRule.mutate({ ruleId: rule.id, active: !rule.active })}
                      className={`p-1.5 rounded-lg border transition-all ${
                        rule.active
                          ? "border-sky-500/30 bg-blue-50 text-sky-500 hover:bg-blue-100"
                          : "border-dark-900/10 bg-white text-dark-600/50 hover:bg-gray-100"
                      }`}
                    >
                      {rule.active ? (
                        <Power className="h-3.5 w-3.5" />
                      ) : (
                        <PowerOff className="h-3.5 w-3.5" />
                      )}
                    </button>
                    <button
                      onClick={() => deleteRule.mutate(rule.id)}
                      className="p-1.5 rounded-lg border border-transparent text-gray-300 hover:text-red-500 hover:bg-red-50 hover:border-red-200 transition-all"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export default function ContextPage() {
  const project = useProject();

  if (!project) {
    return (
      <div className="max-w-[1400px] mx-auto py-8 px-6 md:px-10 w-full">
        <p className="text-dark-600/50">Select a project to configure context.</p>
      </div>
    );
  }

  return (
    <div className="max-w-[1400px] mx-auto py-8 px-6 md:px-10 w-full space-y-10">
      <div>
        <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">Context</h1>
        <p className="text-sm text-dark-600 mt-1">
          Help the AI understand your product and learn from your feedback.
        </p>
      </div>

      <section>
        <div className="mb-4">
          <h2 className="font-semibold font-sans text-dark-900 text-sm">Product Knowledge</h2>
          <p className="text-[11px] text-dark-600/50 mt-0.5">Injected into every AI analysis</p>
        </div>
        <ProductContextEditor projectId={project.id} />
      </section>

      <section>
        <div className="mb-4">
          <h2 className="font-semibold font-sans text-dark-900 text-sm">Learned Rules</h2>
          <p className="text-[11px] text-dark-600/50 mt-0.5">Auto-created from your issue feedback</p>
        </div>
        <FeedbackRulesList projectId={project.id} />
      </section>
    </div>
  );
}
