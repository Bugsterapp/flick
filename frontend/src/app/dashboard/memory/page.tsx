"use client";

import { useProject } from "@/lib/project-context";
import { projectContext } from "@/lib/api";
import { useQuery, useMutation, useQueryClient, keepPreviousData } from "@tanstack/react-query";
import { useState, useEffect } from "react";
import {
  Brain,
  Save,
  Loader2,
  CheckCircle2,
  ShieldOff,
  ShieldAlert,
  TrendingUp,
  Trash2,
  Plus,
  X,
  Zap,
  Hash,
  MessageSquareQuote,
  Power,
  PowerOff,
  CornerDownLeft,
  Lightbulb,
  Pencil,
} from "lucide-react";

const BLOCK_SEPARATOR = "\n";
const MAX_CONTEXT_CHARS = 2000;
const MAX_BLOCK_CHARS = 500;

function serializeBlocks(blocks: string[]): string {
  return blocks.filter((b) => b.trim()).join(BLOCK_SEPARATOR);
}

function deserializeBlocks(text: string): string[] {
  if (!text || !text.trim()) return [];
  return text
    .split(BLOCK_SEPARATOR)
    .map((b) => b.trim())
    .filter(Boolean);
}

function totalChars(blocks: string[]): number {
  return serializeBlocks(blocks).length;
}

function ProductContextEditor({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const [contextBlocks, setContextBlocks] = useState<string[]>([]);
  const [inputValue, setInputValue] = useState("");
  const [editingIndex, setEditingIndex] = useState<number | null>(null);
  const [editValue, setEditValue] = useState("");
  const [saved, setSaved] = useState(false);

  const { data: ctx, isLoading } = useQuery({
    queryKey: ["project-context", projectId],
    queryFn: () => projectContext.get(projectId),
    enabled: !!projectId,
  });

  useEffect(() => {
    if (ctx) {
      setContextBlocks(deserializeBlocks(ctx.product_description || ""));
    }
  }, [ctx]);

  const save = useMutation({
    mutationFn: () =>
      projectContext.update(projectId, {
        product_description: serializeBlocks(contextBlocks),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["project-context", projectId] });
      setSaved(true);
      setTimeout(() => setSaved(false), 3000);
    },
  });

  const usedChars = totalChars(contextBlocks);
  const remainingChars = MAX_CONTEXT_CHARS - usedChars;
  const usagePercent = Math.min(100, Math.round((usedChars / MAX_CONTEXT_CHARS) * 100));
  const isOverLimit = usedChars > MAX_CONTEXT_CHARS;
  const inputTooLong = inputValue.trim().length > MAX_BLOCK_CHARS;
  const wouldExceedTotal = inputValue.trim().length > remainingChars;

  function addBlock() {
    const trimmed = inputValue.trim().slice(0, MAX_BLOCK_CHARS);
    if (!trimmed) return;
    const proposed = [...contextBlocks, trimmed];
    if (totalChars(proposed) > MAX_CONTEXT_CHARS) return;
    setContextBlocks(proposed);
    setInputValue("");
  }

  function removeBlock(idx: number) {
    setContextBlocks(contextBlocks.filter((_, i) => i !== idx));
  }

  function startEditing(idx: number) {
    setEditingIndex(idx);
    setEditValue(contextBlocks[idx]);
  }

  function commitEdit() {
    if (editingIndex === null) return;
    const trimmed = editValue.trim().slice(0, MAX_BLOCK_CHARS);
    if (trimmed) {
      const updated = [...contextBlocks];
      updated[editingIndex] = trimmed;
      if (totalChars(updated) <= MAX_CONTEXT_CHARS) {
        setContextBlocks(updated);
      }
    }
    setEditingIndex(null);
    setEditValue("");
  }

  function cancelEdit() {
    setEditingIndex(null);
    setEditValue("");
  }

  if (isLoading) {
    return (
      <div className="space-y-8 animate-pulse">
        <div>
          <div className="h-5 w-32 bg-gray-200 rounded mb-2"></div>
          <div className="h-4 w-64 bg-gray-100 rounded mb-4"></div>
          <div className="mb-4 space-y-2">
            <div className="h-[50px] w-full bg-gray-50 rounded-lg border border-dark-900/10"></div>
          </div>
          <div className="space-y-2">
            <div className="h-[46px] w-full bg-gray-50 border border-dark-900/10 rounded-lg"></div>
            <div className="h-[46px] w-full bg-gray-50 border border-dark-900/10 rounded-lg"></div>
          </div>
        </div>
        <div className="pt-2 border-t border-dark-900/10">
          <div className="h-[38px] w-36 bg-gray-200 rounded-lg"></div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      {/* Context Blocks Section */}
      <div>
        <label className="block font-semibold font-sans text-dark-900 text-sm mb-2">
          Product Knowledge
        </label>
        <p className="text-sm text-dark-600/70 mb-4">
          Add facts about your product, one per block. These help the AI understand
          expected behavior vs real bugs.
        </p>

        {/* Input field */}
        <div className="mb-4 space-y-2">
          <div className="relative">
            <input
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  addBlock();
                }
              }}
              maxLength={MAX_BLOCK_CHARS}
              disabled={remainingChars <= 0}
              placeholder={remainingChars <= 0
                ? "Context limit reached"
                : 'Type a fact about your product and press Enter'}
              className={`w-full pl-4 pr-24 py-3.5 border rounded-lg bg-white text-sm focus:ring-2 focus:ring-sky-500 outline-none transition-all placeholder:text-dark-600/50 shadow-sm focus:shadow-none focus:translate-x-[2px] focus:translate-y-[2px] ${
                inputTooLong || wouldExceedTotal
                  ? "border-red-400"
                  : "border-dark-900"
              } disabled:opacity-50 disabled:cursor-not-allowed`}
            />
            <button
              onClick={addBlock}
              disabled={!inputValue.trim() || inputTooLong || wouldExceedTotal}
              className="absolute right-2 top-1/2 -translate-y-1/2 inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-mono font-semibold rounded-lg bg-dark-900 text-white hover:bg-sky-500 disabled:opacity-30 disabled:hover:bg-dark-900 transition-colors"
            >
              Add
              <CornerDownLeft className="h-3 w-3" />
            </button>
          </div>
          {inputTooLong && (
            <p className="text-xs text-red-500 font-mono">
              Block too long. Maximum {MAX_BLOCK_CHARS} characters per block.
            </p>
          )}
          {!inputTooLong && wouldExceedTotal && inputValue.trim() && (
            <p className="text-xs text-red-500 font-mono">
              Adding this would exceed the {MAX_CONTEXT_CHARS} character context limit.
            </p>
          )}
        </div>

        {/* Blocks display */}
        {contextBlocks.length === 0 ? (
          <div className="border-2 border-dashed border-dark-900/10 rounded-lg p-8 text-center">
            <Lightbulb className="h-6 w-6 text-gray-300 mx-auto mb-2" />
            <p className="text-sm text-dark-600/50">
              No context added yet. Start typing above to teach the AI about your product.
            </p>
            <div className="flex flex-wrap justify-center gap-2 mt-4">
              {[
                "It's an e-commerce platform",
                "Users can browse and purchase products",
                "The checkout flow has 4 steps",
              ].map((suggestion) => (
                <button
                  key={suggestion}
                  onClick={() => {
                    const proposed = [...contextBlocks, suggestion];
                    if (totalChars(proposed) <= MAX_CONTEXT_CHARS) {
                      setContextBlocks(proposed);
                    }
                  }}
                  className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-mono text-dark-600/70 border border-dark-900/10 rounded-full hover:border-sky-500 hover:text-sky-500 hover:bg-blue-50 transition-all"
                >
                  <Plus className="h-3 w-3" />
                  {suggestion}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="space-y-2">
            {contextBlocks.map((block, idx) => (
              <div
                key={idx}
                className="group/block border border-dark-900/60 rounded-lg bg-white hover:border-dark-900/10 transition-all"
              >
                {editingIndex === idx ? (
                  <div className="p-3">
                    <input
                      autoFocus
                      value={editValue}
                      onChange={(e) => setEditValue(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") { e.preventDefault(); commitEdit(); }
                        if (e.key === "Escape") cancelEdit();
                      }}
                      onBlur={commitEdit}
                      className="w-full px-0 py-0 border-0 bg-transparent text-sm text-dark-900 focus:outline-none"
                    />
                  </div>
                ) : (
                  <div className="flex items-start gap-3 p-3">
                    <div className="mt-0.5 shrink-0 w-5 h-5 rounded-lg bg-sky-500/10 border border-sky-500/20 flex items-center justify-center">
                      <span className="text-[10px] font-mono font-bold text-sky-500">{idx + 1}</span>
                    </div>
                    <p className="flex-1 text-sm text-dark-900 leading-relaxed min-w-0">
                      {block}
                    </p>
                    <div className="flex items-center gap-0.5 shrink-0 opacity-0 group-hover/block:opacity-100 transition-opacity">
                      <button
                        onClick={() => startEditing(idx)}
                        className="p-1.5 rounded-lg text-dark-600/50 hover:text-sky-500 hover:bg-blue-50 transition-colors"
                        title="Edit"
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                      <button
                        onClick={() => removeBlock(idx)}
                        className="p-1.5 rounded-lg text-dark-600/50 hover:text-red-500 hover:bg-red-50 transition-colors"
                        title="Remove"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                )}
              </div>
            ))}
            {/* Usage bar */}
            <div className="pt-3 space-y-1.5">
              <div className="flex items-center justify-between">
                <p className="text-[11px] text-dark-600/50 font-mono">
                  {contextBlocks.length} {contextBlocks.length === 1 ? "block" : "blocks"} &middot; {usedChars.toLocaleString()} / {MAX_CONTEXT_CHARS.toLocaleString()} chars
                </p>
                <p className={`text-[11px] font-mono font-semibold ${
                  isOverLimit ? "text-red-500" : usagePercent > 80 ? "text-orange-500" : "text-dark-600/50"
                }`}>
                  {isOverLimit ? "Over limit!" : `${remainingChars.toLocaleString()} remaining`}
                </p>
              </div>
              <div className="w-full h-1.5 bg-gray-100 rounded-full overflow-hidden border border-dark-900/10">
                <div
                  className={`h-full rounded-full transition-all ${
                    isOverLimit ? "bg-red-500" : usagePercent > 80 ? "bg-orange-400" : "bg-sky-500"
                  }`}
                  style={{ width: `${Math.min(100, usagePercent)}%` }}
                />
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Save */}
      <div className="flex items-center gap-3 pt-2 border-t border-dark-900/10">
        <button
          onClick={() => save.mutate()}
          disabled={save.isPending || isOverLimit}
          className="inline-flex items-center gap-2 px-6 py-2.5 bg-sky-500 text-white text-sm font-semibold rounded-lg hover:bg-sky-600 disabled:opacity-50 border border-transparent shadow-sm hover:shadow-none hover:translate-x-[2px] hover:translate-y-[2px] transition-all"
        >
          {save.isPending ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Save className="h-4 w-4" />
          )}
          Save Context
        </button>
        {saved && (
          <span className="inline-flex items-center gap-1.5 text-sm font-medium text-green-600 bg-green-50 px-3 py-1.5 rounded-lg border border-green-200">
            <CheckCircle2 className="h-4 w-4" />
            Saved
          </span>
        )}
      </div>
    </div>
  );
}

const RULE_TYPE_CONFIG = {
  suppress: { label: "Suppress", icon: ShieldOff, color: "text-red-600", bg: "bg-red-50", borderColor: "border-red-200" },
  deprioritize: { label: "Deprioritize", icon: ShieldAlert, color: "text-orange-600", bg: "bg-orange-50", borderColor: "border-orange-200" },
  boost: { label: "Boost", icon: TrendingUp, color: "text-green-600", bg: "bg-green-50", borderColor: "border-green-200" },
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
      <div className="space-y-5 animate-pulse">
        <div className="grid grid-cols-3 gap-3">
          {[1, 2, 3].map((i) => (
            <div key={i} className="border border-dark-900/10 rounded-lg px-4 py-3 bg-gray-50 shadow-sm h-[74px]"></div>
          ))}
        </div>
        <div className="flex items-center gap-1 border-b border-dark-900/20">
          {[1, 2, 3].map((i) => (
            <div key={i} className="h-9 w-24 bg-gray-100 rounded-t-lg mx-2"></div>
          ))}
        </div>
        <div className="space-y-3">
          {[1, 2, 3].map((i) => (
            <div key={i} className="border border-dark-900/10 rounded-lg bg-gray-50 h-[100px]"></div>
          ))}
        </div>
      </div>
    );
  }

  if (!rules || rules.length === 0) {
    return (
      <div className="border-2 border-dashed border-dark-900/10 rounded-lg p-10 text-center">
        <div className="w-12 h-12 rounded-full border-2 border-dashed border-dark-900/10 flex items-center justify-center mx-auto mb-4">
          <Brain className="h-6 w-6 text-gray-300" />
        </div>
        <p className="text-sm font-semibold text-dark-900">No learned rules yet</p>
        <p className="text-xs text-dark-600/70 mt-1.5 max-w-sm mx-auto">
          Rules are automatically created when you give feedback on issues &mdash;
          mark as false positive, not relevant, delete, send to Linear, or resolve.
        </p>
      </div>
    );
  }

  const suppressCount = rules.filter((r) => (r.rule_type === "suppress" || r.rule_type === "deprioritize") && r.active).length;
  const boostCount = rules.filter((r) => r.rule_type === "boost" && r.active).length;
  const totalMatches = rules.reduce((sum, r) => sum + r.match_count, 0);

  const filteredRules = rules.filter((r) => {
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
    <div className={`space-y-5 transition-opacity duration-200 ${isFetching ? 'opacity-50 pointer-events-none' : 'opacity-100'}`}>
      {/* Metric cards */}
      <div className="grid grid-cols-3 gap-3">
        <div className="border border-dark-900/10 rounded-lg px-4 py-3 bg-red-50 shadow-sm">
          <div className="flex items-center gap-2 mb-1">
            <ShieldOff className="h-4 w-4 text-red-500" />
            <p className="text-xs font-mono text-red-600/70 uppercase tracking-wider font-semibold">Suppress</p>
          </div>
          <p className="text-3xl font-bold font-mono text-dark-900">{suppressCount}</p>
        </div>
        <div className="border border-dark-900/10 rounded-lg px-4 py-3 bg-green-50 shadow-sm">
          <div className="flex items-center gap-2 mb-1">
            <TrendingUp className="h-4 w-4 text-green-500" />
            <p className="text-xs font-mono text-green-600/70 uppercase tracking-wider font-semibold">Boost</p>
          </div>
          <p className="text-3xl font-bold font-mono text-dark-900">{boostCount}</p>
        </div>
        <div className="border border-dark-900/10 rounded-lg px-4 py-3 bg-blue-50 shadow-sm">
          <div className="flex items-center gap-2 mb-1">
            <Zap className="h-4 w-4 text-blue-500" />
            <p className="text-xs font-mono text-blue-600/70 uppercase tracking-wider font-semibold">Matches</p>
          </div>
          <p className="text-3xl font-bold font-mono text-dark-900">{totalMatches}</p>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex items-center gap-1 border-b border-dark-900/20">
        {tabs.map((tab) => (
          <button
            key={tab.key}
            onClick={() => setActiveTab(tab.key)}
            className={`px-4 py-2.5 text-xs font-mono font-semibold uppercase tracking-wider border-b-2 transition-colors ${
              activeTab === tab.key
                ? "border-sky-500 text-sky-500"
                : "border-transparent text-dark-600/50 hover:text-dark-900 hover:border-dark-900/10"
            }`}
          >
            {tab.label}
            <span className={`ml-1.5 inline-flex items-center justify-center min-w-[20px] h-5 px-1.5 rounded-full text-[10px] font-bold ${
              activeTab === tab.key
                ? "bg-sky-500 text-white"
                : "bg-gray-100 text-dark-600/70"
            }`}>
              {tab.count}
            </span>
          </button>
        ))}
      </div>

      {/* Rule cards */}
      {filteredRules.length === 0 ? (
        <div className="text-center py-8 text-dark-600/50">
          <p className="text-sm">No {activeTab === "all" ? "" : activeTab} rules found.</p>
        </div>
      ) : (
        <div className="space-y-3">
          {filteredRules.map((rule) => {
            const config = RULE_TYPE_CONFIG[rule.rule_type as keyof typeof RULE_TYPE_CONFIG] || RULE_TYPE_CONFIG.suppress;
            const Icon = config.icon;

            return (
              <div
                key={rule.id}
                className={`border rounded-lg overflow-hidden transition-all ${
                  rule.active
                    ? "border-dark-900/10 bg-white shadow-sm"
                    : "border-dark-900/10 bg-vanilla-100/50"
                }`}
              >
                <div className="p-4">
                  <div className="flex items-start justify-between gap-4">
                    {/* Left content */}
                    <div className="flex-1 min-w-0">
                      {/* Badges row */}
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className={`inline-flex items-center gap-1 px-2.5 py-1 text-[10px] font-mono font-bold rounded-lg border uppercase tracking-wider ${config.bg} ${config.color} ${config.borderColor}`}>
                          <Icon className="h-3 w-3" />
                          {config.label}
                        </span>
                        <span className="inline-flex items-center gap-1 px-2.5 py-1 text-[10px] font-mono font-semibold rounded-lg border border-dark-900/10 bg-vanilla-200 text-dark-900 uppercase tracking-wider">
                          <Hash className="h-2.5 w-2.5" />
                          {rule.signal}
                        </span>
                        <span className="text-[10px] font-mono text-dark-600/50 uppercase tracking-wider px-1">
                          via {FEEDBACK_LABELS[rule.source_feedback] || rule.source_feedback}
                        </span>
                        {!rule.active && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 text-[10px] font-mono font-semibold rounded-lg bg-gray-200 text-dark-600/70 uppercase tracking-wider">
                            <PowerOff className="h-2.5 w-2.5" />
                            Inactive
                          </span>
                        )}
                      </div>

                      {/* URL / element patterns */}
                      {(rule.url_pattern || rule.element_pattern) && (
                        <div className="flex items-center gap-2 mt-2.5 flex-wrap">
                          {rule.url_pattern && (
                            <code className="inline-block font-mono text-[11px] bg-gray-100 text-gray-700 px-2 py-1 rounded-lg border border-dark-900/10 truncate max-w-md" title={rule.url_pattern}>
                              {rule.url_pattern}
                            </code>
                          )}
                          {rule.element_pattern && (
                            <code className="inline-block font-mono text-[11px] bg-purple-50 text-purple-700 px-2 py-1 rounded-lg border border-purple-200 truncate max-w-xs" title={rule.element_pattern}>
                              el: {rule.element_pattern}
                            </code>
                          )}
                        </div>
                      )}

                      {/* Feedback note */}
                      {rule.feedback_note && (
                        <div className="mt-3 flex items-start gap-2 bg-vanilla-200/50 rounded-lg px-3 py-2.5 border border-dark-900/10">
                          <MessageSquareQuote className="h-3.5 w-3.5 text-dark-600/50 mt-0.5 shrink-0" />
                          <p className="text-xs text-dark-600 leading-relaxed">
                            {rule.feedback_note}
                          </p>
                        </div>
                      )}

                      {/* Meta row */}
                      <div className="flex items-center gap-4 mt-3">
                        <span className="inline-flex items-center gap-1 text-[10px] font-mono text-dark-600/50 uppercase tracking-wider">
                          <Zap className="h-2.5 w-2.5" />
                          {rule.match_count} {rule.match_count === 1 ? "match" : "matches"}
                        </span>
                        <span className="text-[10px] font-mono text-dark-600/50 uppercase tracking-wider">
                          Created {new Date(rule.created_at).toLocaleDateString()}
                        </span>
                      </div>
                    </div>

                    {/* Actions */}
                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        onClick={() => toggleRule.mutate({ ruleId: rule.id, active: !rule.active })}
                        className={`p-2 rounded-lg border transition-all ${
                          rule.active
                            ? "border-sky-500/30 bg-blue-50 text-sky-500 hover:bg-blue-100"
                            : "border-dark-900/10 bg-white text-dark-600/50 hover:bg-gray-100 hover:text-dark-900"
                        }`}
                        title={rule.active ? "Disable rule" : "Enable rule"}
                      >
                        {rule.active ? (
                          <Power className="h-4 w-4" />
                        ) : (
                          <PowerOff className="h-4 w-4" />
                        )}
                      </button>
                      <button
                        onClick={() => deleteRule.mutate(rule.id)}
                        className="p-2 rounded-lg border border-transparent text-gray-300 hover:text-red-500 hover:bg-red-50 hover:border-red-200 transition-all"
                        title="Delete rule"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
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

export default function MemoryPage() {
  const project = useProject();

  if (!project) {
    return (
      <div className="max-w-[1400px] mx-auto py-8 px-6 md:px-10 w-full">
        <p className="text-dark-600/50">Select a project to configure memory.</p>
      </div>
    );
  }

  return (
    <div className="max-w-[1400px] mx-auto py-8 px-6 md:px-10 w-full space-y-8">
      {/* Header */}
      <div className="flex items-start justify-between border-b border-dark-900/10 pb-6">
        <div className="flex items-start gap-3">
          <div className="w-10 h-10 rounded-lg border border-dark-900/10 bg-sky-500 shadow-sm flex items-center justify-center shrink-0">
            <Brain className="h-5 w-5 text-white" />
          </div>
          <div>
            <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">Memory</h1>
            <p className="text-sm text-dark-600/70 mt-1 max-w-lg">
              Teach the AI about your product and let it learn from your feedback to improve
              bug detection over time.
            </p>
          </div>
        </div>
      </div>

      {/* Product Context Section */}
      <div className="border border-dark-900/10 rounded-lg bg-white shadow-sm">
        <div className="flex items-center gap-2.5 px-6 py-4 border-b border-dark-900/15 bg-vanilla-200/30 rounded-t-lg">
          <div className="w-7 h-7 rounded-lg border border-dark-900/10 bg-white flex items-center justify-center">
            <Brain className="h-4 w-4 text-sky-500" />
          </div>
          <div>
            <h2 className="font-semibold font-sans text-dark-900 text-sm">
              Product Context
            </h2>
            <p className="text-[11px] text-dark-600/50 mt-0.5">Injected into every AI analysis</p>
          </div>
        </div>
        <div className="p-6">
          <ProductContextEditor projectId={project.id} />
        </div>
      </div>

      {/* Learned Rules Section */}
      <div className="border border-dark-900/10 rounded-lg bg-white shadow-sm">
        <div className="flex items-center gap-2.5 px-6 py-4 border-b border-dark-900/15 bg-vanilla-200/30 rounded-t-lg">
          <div className="w-7 h-7 rounded-lg border border-dark-900/10 bg-white flex items-center justify-center">
            <ShieldAlert className="h-4 w-4 text-sky-500" />
          </div>
          <div>
            <h2 className="font-semibold font-sans text-dark-900 text-sm">
              Learned Rules
            </h2>
            <p className="text-[11px] text-dark-600/50 mt-0.5">Auto-created from your issue feedback</p>
          </div>
        </div>
        <div className="p-6">
          <FeedbackRulesList projectId={project.id} />
        </div>
      </div>
    </div>
  );
}
