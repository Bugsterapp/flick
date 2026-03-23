"use client";

import { useProject } from "@/lib/project-context";
import { sessionRules, type SessionRuleData } from "@/lib/api";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  Plus,
  Loader2,
  Trash2,
  Power,
  PowerOff,
  Pencil,
  Play,
  X,
  ChevronDown,
  ChevronUp,
  Zap,
  Clock,
  Tag,
} from "lucide-react";

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

interface PropertyFilter {
  key: string;
  value: string;
}

interface AgentFormState {
  name: string;
  posthog_event_name: string;
  property_filters: PropertyFilter[];
  verification_prompt: string;
  window_before_min: number;
  window_after_min: number;
  output_categories: string[];
}

const EMPTY_FORM: AgentFormState = {
  name: "",
  posthog_event_name: "",
  property_filters: [],
  verification_prompt: "",
  window_before_min: 1,
  window_after_min: 7,
  output_categories: [],
};

function formToApi(form: AgentFormState) {
  const filters: Record<string, string | string[]> = {};
  for (const pf of form.property_filters) {
    if (!pf.key.trim()) continue;
    const vals = pf.value.split(",").map((v) => v.trim()).filter(Boolean);
    filters[pf.key.trim()] = vals.length === 1 ? vals[0] : vals;
  }
  const categories = form.output_categories.filter((c) => c.trim());
  return {
    name: form.name,
    posthog_event_name: form.posthog_event_name,
    property_filters: filters,
    verification_prompt: form.verification_prompt,
    window_before_ms: Math.round(form.window_before_min * 60_000),
    window_after_ms: Math.round(form.window_after_min * 60_000),
    output_categories: categories.length > 0 ? categories : null,
  };
}

function ruleToForm(rule: SessionRuleData): AgentFormState {
  const filters: PropertyFilter[] = Object.entries(rule.property_filters || {}).map(
    ([key, value]) => ({
      key,
      value: Array.isArray(value) ? value.join(", ") : String(value),
    }),
  );
  return {
    name: rule.name,
    posthog_event_name: rule.posthog_event_name,
    property_filters: filters,
    verification_prompt: rule.verification_prompt,
    window_before_min: Math.round(rule.window_before_ms / 60_000),
    window_after_min: Math.round(rule.window_after_ms / 60_000),
    output_categories: rule.output_categories || [],
  };
}

// ---------------------------------------------------------------------------
// Agent Form
// ---------------------------------------------------------------------------

function AgentForm({
  initial,
  onSubmit,
  onCancel,
  isPending,
  submitLabel,
}: {
  initial: AgentFormState;
  onSubmit: (data: AgentFormState) => void;
  onCancel: () => void;
  isPending: boolean;
  submitLabel: string;
}) {
  const [form, setForm] = useState<AgentFormState>(initial);

  const update = <K extends keyof AgentFormState>(key: K, value: AgentFormState[K]) =>
    setForm((prev) => ({ ...prev, [key]: value }));

  const addFilter = () =>
    setForm((prev) => ({
      ...prev,
      property_filters: [...prev.property_filters, { key: "", value: "" }],
    }));

  const removeFilter = (idx: number) =>
    setForm((prev) => ({
      ...prev,
      property_filters: prev.property_filters.filter((_, i) => i !== idx),
    }));

  const updateFilter = (idx: number, field: "key" | "value", val: string) =>
    setForm((prev) => ({
      ...prev,
      property_filters: prev.property_filters.map((pf, i) =>
        i === idx ? { ...pf, [field]: val } : pf,
      ),
    }));

  const isValid =
    form.name.trim() &&
    form.posthog_event_name.trim() &&
    form.verification_prompt.trim() &&
    form.window_before_min >= 0 &&
    form.window_after_min > 0;

  return (
    <div className="border border-dark-900/10 rounded-lg bg-white p-5 space-y-5">
      {/* Name */}
      <div>
        <label className="block text-xs font-semibold text-dark-900 mb-1.5">Agent Name</label>
        <input
          type="text"
          value={form.name}
          onChange={(e) => update("name", e.target.value)}
          placeholder="e.g. Paid onboarding verification"
          className="w-full px-3 py-2 border border-dark-900/10 rounded-lg text-sm focus:ring-2 focus:ring-sky-500 outline-none"
        />
      </div>

      {/* Event Name */}
      <div>
        <label className="block text-xs font-semibold text-dark-900 mb-1.5">PostHog Event Name</label>
        <input
          type="text"
          value={form.posthog_event_name}
          onChange={(e) => update("posthog_event_name", e.target.value)}
          placeholder="e.g. paid_onboarding_started"
          className="w-full px-3 py-2 border border-dark-900/10 rounded-lg text-sm font-mono focus:ring-2 focus:ring-sky-500 outline-none"
        />
        <p className="text-[10px] text-dark-600/50 mt-1">
          Sessions containing this event will be routed to this agent instead of generic analysis.
        </p>
      </div>

      {/* Property Filters */}
      <div>
        <label className="block text-xs font-semibold text-dark-900 mb-1.5">
          Property Filters <span className="font-normal text-dark-600/50">(optional)</span>
        </label>
        {form.property_filters.map((pf, idx) => (
          <div key={idx} className="flex items-center gap-2 mb-2">
            <input
              type="text"
              value={pf.key}
              onChange={(e) => updateFilter(idx, "key", e.target.value)}
              placeholder="property key"
              className="flex-1 px-3 py-1.5 border border-dark-900/10 rounded-lg text-sm font-mono focus:ring-2 focus:ring-sky-500 outline-none"
            />
            <span className="text-xs text-dark-600/40">=</span>
            <input
              type="text"
              value={pf.value}
              onChange={(e) => updateFilter(idx, "value", e.target.value)}
              placeholder="value (comma-separated for OR)"
              className="flex-1 px-3 py-1.5 border border-dark-900/10 rounded-lg text-sm font-mono focus:ring-2 focus:ring-sky-500 outline-none"
            />
            <button
              onClick={() => removeFilter(idx)}
              className="p-1 text-dark-600/40 hover:text-red-500 transition-colors"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}
        <button
          onClick={addFilter}
          className="text-xs text-sky-500 hover:text-sky-600 font-medium transition-colors"
        >
          + Add property filter
        </button>
      </div>

      {/* Verification Goal */}
      <div>
        <label className="block text-xs font-semibold text-dark-900 mb-1.5">Verification Goal</label>
        <textarea
          value={form.verification_prompt}
          onChange={(e) => update("verification_prompt", e.target.value)}
          placeholder="Describe what the AI should verify in the video. e.g. 'Verify that the UI shows ~500k credits (not 2,000 free tier) and the plan label is not Free.'"
          rows={4}
          className="w-full px-3 py-2 border border-dark-900/10 rounded-lg text-sm resize-none focus:ring-2 focus:ring-sky-500 outline-none leading-relaxed"
        />
      </div>

      {/* Output Categories */}
      <div>
        <label className="block text-xs font-semibold text-dark-900 mb-1.5">
          Output Categories <span className="font-normal text-dark-600/50">(optional)</span>
        </label>
        <p className="text-[10px] text-dark-600/50 mb-2">
          Define custom result categories the AI should use. Leave empty to use default categories
          (broken_flow, ux_confusion, silent_failure, etc.).
        </p>
        <div className="flex flex-wrap gap-2 mb-2">
          {form.output_categories.map((cat, idx) => (
            <span
              key={idx}
              className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-mono bg-vanilla-200 border border-dark-900/10 rounded-lg"
            >
              {cat}
              <button
                onClick={() =>
                  update(
                    "output_categories",
                    form.output_categories.filter((_, i) => i !== idx),
                  )
                }
                className="text-dark-600/40 hover:text-red-500 transition-colors"
              >
                <X className="h-3 w-3" />
              </button>
            </span>
          ))}
        </div>
        <div className="flex items-center gap-2">
          <input
            type="text"
            placeholder="e.g. drop_off, error, confusion"
            className="flex-1 px-3 py-1.5 border border-dark-900/10 rounded-lg text-sm font-mono focus:ring-2 focus:ring-sky-500 outline-none"
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === ",") {
                e.preventDefault();
                const input = e.currentTarget;
                const val = input.value.trim().replace(/,$/,"");
                if (val && !form.output_categories.includes(val)) {
                  update("output_categories", [...form.output_categories, val]);
                  input.value = "";
                }
              }
            }}
            onBlur={(e) => {
              const val = e.currentTarget.value.trim().replace(/,$/,"");
              if (val && !form.output_categories.includes(val)) {
                update("output_categories", [...form.output_categories, val]);
                e.currentTarget.value = "";
              }
            }}
          />
          <span className="text-[10px] text-dark-600/40">Press Enter or comma to add</span>
        </div>
      </div>

      {/* Window */}
      <div>
        <label className="block text-xs font-semibold text-dark-900 mb-1.5">Research Window</label>
        <p className="text-[10px] text-dark-600/50 mb-2">
          How much video to analyze before and after the event.
        </p>
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2">
            <input
              type="number"
              min={0}
              max={30}
              value={form.window_before_min}
              onChange={(e) => update("window_before_min", Math.max(0, Number(e.target.value)))}
              className="w-16 px-2 py-1.5 border border-dark-900/10 rounded-lg text-sm text-center font-mono focus:ring-2 focus:ring-sky-500 outline-none"
            />
            <span className="text-xs text-dark-600/70">min before</span>
          </div>
          <div className="flex items-center gap-2">
            <input
              type="number"
              min={1}
              max={30}
              value={form.window_after_min}
              onChange={(e) => update("window_after_min", Math.max(1, Number(e.target.value)))}
              className="w-16 px-2 py-1.5 border border-dark-900/10 rounded-lg text-sm text-center font-mono focus:ring-2 focus:ring-sky-500 outline-none"
            />
            <span className="text-xs text-dark-600/70">min after</span>
          </div>
          <span className="text-[10px] text-dark-600/40 font-mono">
            = {form.window_before_min + form.window_after_min} min total
          </span>
        </div>
      </div>

      {/* Actions */}
      <div className="flex items-center justify-end gap-3 pt-2 border-t border-dark-900/5">
        <button
          onClick={onCancel}
          className="px-4 py-2 text-sm font-medium text-dark-600 hover:text-dark-900 transition-colors"
        >
          Cancel
        </button>
        <button
          onClick={() => onSubmit(form)}
          disabled={!isValid || isPending}
          className="inline-flex items-center gap-2 px-4 py-2 bg-dark-900 text-white text-sm font-semibold rounded-lg hover:bg-dark-900/90 disabled:opacity-50 transition-colors"
        >
          {isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          {submitLabel}
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// Agent Card
// ---------------------------------------------------------------------------

function AgentCard({
  rule,
  projectId,
}: {
  rule: SessionRuleData;
  projectId: string;
}) {
  const queryClient = useQueryClient();
  const [expanded, setExpanded] = useState(false);
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [showTrigger, setShowTrigger] = useState(false);
  const [triggerCount, setTriggerCount] = useState(10);

  const triggerMut = useMutation({
    mutationFn: () => sessionRules.trigger(projectId, rule.id, triggerCount),
    onSuccess: () => {
      setShowTrigger(false);
    },
  });

  const toggle = useMutation({
    mutationFn: () => sessionRules.update(projectId, rule.id, { active: !rule.active }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["session-rules", projectId] }),
  });

  const remove = useMutation({
    mutationFn: () => sessionRules.delete(projectId, rule.id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["session-rules", projectId] }),
  });

  const updateMut = useMutation({
    mutationFn: (data: AgentFormState) => sessionRules.update(projectId, rule.id, formToApi(data)),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["session-rules", projectId] });
      setEditing(false);
    },
  });

  if (editing) {
    return (
      <AgentForm
        initial={ruleToForm(rule)}
        onSubmit={(data) => updateMut.mutate(data)}
        onCancel={() => setEditing(false)}
        isPending={updateMut.isPending}
        submitLabel="Save Changes"
      />
    );
  }

  const filterCount = Object.keys(rule.property_filters || {}).length;
  const totalWindowMin = Math.round((rule.window_before_ms + rule.window_after_ms) / 60_000);

  return (
    <div
      className={`border rounded-lg transition-all ${
        rule.active ? "border-dark-900/10 bg-white" : "border-dark-900/10 bg-vanilla-100/50 opacity-60"
      }`}
    >
      {/* Header */}
      <div className="p-4 flex items-start justify-between gap-3">
        <button
          onClick={() => setExpanded(!expanded)}
          className="flex-1 min-w-0 text-left"
        >
          <div className="flex items-center gap-2 flex-wrap">
            <span className="font-semibold text-sm text-dark-900">{rule.name}</span>
            {rule.active ? (
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 text-[10px] font-mono font-bold rounded border border-green-200 bg-green-50 text-green-600 uppercase tracking-wider">
                Active
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 text-[10px] font-mono font-bold rounded border border-dark-900/10 bg-gray-50 text-dark-600/50 uppercase tracking-wider">
                Paused
              </span>
            )}
          </div>
          <div className="flex items-center gap-3 mt-1.5">
            <span className="inline-flex items-center gap-1 text-[11px] font-mono text-dark-600/70">
              <Zap className="h-3 w-3" />
              {rule.posthog_event_name}
            </span>
            {filterCount > 0 && (
              <span className="inline-flex items-center gap-1 text-[11px] text-dark-600/50">
                <Tag className="h-3 w-3" />
                {filterCount} filter{filterCount > 1 ? "s" : ""}
              </span>
            )}
            <span className="inline-flex items-center gap-1 text-[11px] text-dark-600/50">
              <Clock className="h-3 w-3" />
              {totalWindowMin} min window
            </span>
          </div>
        </button>

        <div className="flex items-center gap-1 shrink-0">
          {expanded ? (
            <ChevronUp className="h-4 w-4 text-dark-600/40" />
          ) : (
            <ChevronDown className="h-4 w-4 text-dark-600/40" />
          )}
        </div>
      </div>

      {/* Expanded details */}
      {expanded && (
        <div className="px-4 pb-4 space-y-3 border-t border-dark-900/5 pt-3">
          {/* Verification prompt */}
          <div>
            <span className="text-[10px] font-semibold text-dark-600/50 uppercase tracking-wider">
              Verification Goal
            </span>
            <p className="text-sm text-dark-900 mt-1 leading-relaxed whitespace-pre-wrap">
              {rule.verification_prompt}
            </p>
          </div>

          {/* Property filters */}
          {filterCount > 0 && (
            <div>
              <span className="text-[10px] font-semibold text-dark-600/50 uppercase tracking-wider">
                Property Filters
              </span>
              <div className="mt-1 flex flex-wrap gap-1.5">
                {Object.entries(rule.property_filters).map(([key, val]) => (
                  <span
                    key={key}
                    className="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-mono bg-vanilla-200 border border-dark-900/10 rounded"
                  >
                    {key} = {Array.isArray(val) ? val.join(", ") : val}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Output Categories */}
          {rule.output_categories && rule.output_categories.length > 0 && (
            <div>
              <span className="text-[10px] font-semibold text-dark-600/50 uppercase tracking-wider">
                Output Categories
              </span>
              <div className="mt-1 flex flex-wrap gap-1.5">
                {rule.output_categories.map((cat) => (
                  <span
                    key={cat}
                    className="inline-flex items-center px-2 py-0.5 text-[11px] font-mono bg-vanilla-200 border border-dark-900/10 rounded"
                  >
                    {cat}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Window */}
          <div>
            <span className="text-[10px] font-semibold text-dark-600/50 uppercase tracking-wider">
              Research Window
            </span>
            <p className="text-sm text-dark-600 mt-1 font-mono">
              {Math.round(rule.window_before_ms / 60_000)} min before &middot;{" "}
              {Math.round(rule.window_after_ms / 60_000)} min after
            </p>
          </div>

          {/* Actions */}
          <div className="flex items-center gap-2 pt-2 flex-wrap">
            {!showTrigger ? (
              <button
                onClick={() => setShowTrigger(true)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-sky-200 bg-sky-50 text-sky-700 hover:bg-sky-100 rounded-lg transition-colors"
              >
                <Play className="h-3 w-3" />
                Run
              </button>
            ) : (
              <div className="inline-flex items-center gap-2">
                <input
                  type="number"
                  min={1}
                  max={100}
                  value={triggerCount}
                  onChange={(e) =>
                    setTriggerCount(Math.max(1, Math.min(100, Number(e.target.value))))
                  }
                  className="w-16 px-2 py-1 border border-dark-900/10 rounded-lg text-xs text-center font-mono"
                />
                <span className="text-[10px] text-dark-600/50">sessions</span>
                <button
                  onClick={() => triggerMut.mutate()}
                  disabled={triggerMut.isPending}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-sky-500 text-white rounded-lg hover:bg-sky-600 transition-colors"
                >
                  {triggerMut.isPending ? (
                    <Loader2 className="h-3 w-3 animate-spin" />
                  ) : (
                    <Play className="h-3 w-3" />
                  )}
                  Run
                </button>
                <button
                  onClick={() => setShowTrigger(false)}
                  className="text-xs text-dark-600/50 hover:text-dark-900 transition-colors"
                >
                  Cancel
                </button>
              </div>
            )}
            <button
              onClick={() => setEditing(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-dark-900/10 rounded-lg hover:bg-dark-900/5 transition-colors"
            >
              <Pencil className="h-3 w-3" />
              Edit
            </button>
            <button
              onClick={() => toggle.mutate()}
              disabled={toggle.isPending}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border rounded-lg transition-colors ${
                rule.active
                  ? "border-amber-200 bg-amber-50 text-amber-700 hover:bg-amber-100"
                  : "border-green-200 bg-green-50 text-green-700 hover:bg-green-100"
              }`}
            >
              {rule.active ? (
                <>
                  <PowerOff className="h-3 w-3" /> Pause
                </>
              ) : (
                <>
                  <Power className="h-3 w-3" /> Activate
                </>
              )}
            </button>
            {!confirmDelete ? (
              <button
                onClick={() => setConfirmDelete(true)}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium border border-transparent text-dark-600/40 hover:text-red-500 hover:bg-red-50 hover:border-red-200 rounded-lg transition-all"
              >
                <Trash2 className="h-3 w-3" />
                Delete
              </button>
            ) : (
              <div className="inline-flex items-center gap-2">
                <button
                  onClick={() => remove.mutate()}
                  disabled={remove.isPending}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-red-500 text-white rounded-lg hover:bg-red-600 transition-colors"
                >
                  {remove.isPending ? (
                    <Loader2 className="h-3 w-3 animate-spin" />
                  ) : (
                    <Trash2 className="h-3 w-3" />
                  )}
                  Confirm
                </button>
                <button
                  onClick={() => setConfirmDelete(false)}
                  className="text-xs text-dark-600/50 hover:text-dark-900 transition-colors"
                >
                  Cancel
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

export default function ResearchAgentsPage() {
  const project = useProject();
  const queryClient = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);

  const { data: rules, isLoading } = useQuery({
    queryKey: ["session-rules", project?.id],
    queryFn: () => sessionRules.list(project!.id),
    enabled: !!project?.id,
  });

  const createMut = useMutation({
    mutationFn: (data: AgentFormState) => sessionRules.create(project!.id, formToApi(data)),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["session-rules", project?.id] });
      setShowCreate(false);
    },
  });

  if (!project) {
    return (
      <div className="max-w-[1400px] mx-auto py-8 px-6 md:px-10 w-full">
        <p className="text-dark-600/50">Select a project to configure research agents.</p>
      </div>
    );
  }

  return (
    <div className="max-w-[1400px] mx-auto py-8 px-6 md:px-10 w-full space-y-8">
      {/* Header */}
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-xl font-semibold font-sans text-dark-900 tracking-tight">
            Research Agents
          </h1>
          <p className="text-sm text-dark-600 mt-1">
            Define custom rules to analyze sessions matching specific PostHog events.
          </p>
        </div>
        {!showCreate && (
          <button
            onClick={() => setShowCreate(true)}
            className="inline-flex items-center gap-2 px-4 py-2 bg-dark-900 text-white text-sm font-semibold rounded-lg hover:bg-dark-900/90 transition-colors"
          >
            <Plus className="h-4 w-4" />
            New Agent
          </button>
        )}
      </div>

      {/* Create form */}
      {showCreate && (
        <AgentForm
          initial={EMPTY_FORM}
          onSubmit={(data) => createMut.mutate(data)}
          onCancel={() => setShowCreate(false)}
          isPending={createMut.isPending}
          submitLabel="Create Agent"
        />
      )}

      {/* Agent list */}
      {isLoading ? (
        <div className="space-y-3 animate-pulse">
          {[1, 2].map((i) => (
            <div key={i} className="border border-dark-900/10 rounded-lg bg-gray-50 h-[80px]" />
          ))}
        </div>
      ) : !rules || rules.length === 0 ? (
        !showCreate && (
          <div className="border-2 border-dashed border-dark-900/10 rounded-lg p-10 text-center">
            <Zap className="h-8 w-8 text-dark-600/20 mx-auto mb-3" />
            <p className="text-sm text-dark-600/50 mb-1">No research agents yet.</p>
            <p className="text-xs text-dark-600/40">
              Create an agent to analyze sessions matching specific events with a custom verification prompt.
            </p>
          </div>
        )
      ) : (
        <div className="space-y-2">
          {rules.map((rule) => (
            <AgentCard key={rule.id} rule={rule} projectId={project.id} />
          ))}
        </div>
      )}
    </div>
  );
}
