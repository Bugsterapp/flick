import re

modal_code_template = """{func_name}({{
  {mode_prop}
  draft,
  setDraft,
  onSave,
  onClose,
}}: {{
  {mode_type}
  draft: WatcherDraft;
  setDraft: (d: WatcherDraft) => void;
  onSave: () => void;
  onClose: () => void;
}}) {{
  const [activeStep, setActiveStep] = useState<"identity" | "trigger" | "instructions" | "limits">("identity");

  const STEPS = [
    {{ id: "identity", label: "Identity", icon: Target }},
    {{ id: "trigger", label: "Trigger & Filters", icon: Zap }},
    {{ id: "instructions", label: "Instructions", icon: TerminalSquare }},
    {{ id: "limits", label: "Limits", icon: Database }},
  ] as const;

  const MODES: {{ value: DetectionMode; label: string }}[] = [
    {{ value: "unified", label: "Unified" }},
    {{ value: "event_centric", label: "Event-Centric" }},
    {{ value: "agentic", label: "Agentic" }},
  ];

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-dark-900/40 backdrop-blur-sm px-4 pt-[8vh] overflow-y-auto pb-10"
      onClick={{onClose}}
    >
      <div
        className="bg-[#FAFAFA] rounded-[24px] shadow-2xl w-full max-w-4xl relative animate-in fade-in slide-in-from-bottom-4 duration-300 overflow-hidden flex flex-col md:flex-row border border-dark-900/10"
        onClick={{(e) => e.stopPropagation()}}
      >
        {/* Left Sidebar - Pipeline Steps */}
        <div className="w-full md:w-64 bg-white border-b md:border-b-0 md:border-r border-dark-900/10 p-6 shrink-0 flex flex-col">
          <div className="flex items-center justify-between mb-8">
            <h3 className="text-lg font-semibold text-dark-900">
              {modal_title}
            </h3>
            <button
              onClick={{onClose}}
              className="text-dark-600/40 hover:text-dark-900 transition-colors p-1.5 rounded-lg hover:bg-dark-900/5 md:hidden"
            >
              <X className="h-5 w-5" />
            </button>
          </div>

          <div className="flex-1 space-y-2">
            {{STEPS.map((step, idx) => {{
              const Icon = step.icon;
              const isActive = activeStep === step.id;
              const isPast = STEPS.findIndex(s => s.id === activeStep) > idx;
              
              return (
                <div key={{step.id}} className="relative">
                  {{idx !== STEPS.length - 1 && (
                    <div className="absolute left-[19px] top-10 bottom-[-8px] w-px bg-dark-900/10" />
                  )}}
                  <button
                    onClick={{() => setActiveStep(step.id)}}
                    className={{`w-full flex items-center gap-3 p-2 rounded-xl transition-all duration-200 text-left ${{
                      isActive 
                        ? "bg-dark-900/5 text-dark-900 font-medium" 
                        : isPast 
                          ? "text-dark-900 hover:bg-dark-900/5" 
                          : "text-dark-600/50 hover:text-dark-900 hover:bg-dark-900/5"
                    }}`}}
                  >
                    <div className={{`w-6 h-6 rounded-md flex items-center justify-center shrink-0 transition-colors ${{
                      isActive 
                        ? "bg-dark-900 text-white" 
                        : isPast
                          ? "bg-dark-900/10 text-dark-900"
                          : "bg-dark-900/5 text-dark-600/50"
                    }}`}}>
                      <Icon className="h-3.5 w-3.5" />
                    </div>
                    <span className="text-sm">{{step.label}}</span>
                  </button>
                </div>
              );
            }})}}
          </div>
        </div>

        {/* Right Content Area */}
        <div className="flex-1 flex flex-col bg-[#FAFAFA] relative">
          <button
            onClick={{onClose}}
            className="absolute top-6 right-6 text-dark-600/40 hover:text-dark-900 transition-colors p-1.5 rounded-lg hover:bg-dark-900/5 hidden md:block z-10"
          >
            <X className="h-5 w-5" />
          </button>

          <div className="flex-1 p-8 overflow-y-auto max-h-[60vh] md:max-h-[70vh]">
            <motion.div
              key={{activeStep}}
              initial={{{{ opacity: 0, x: 10 }}}}
              animate={{{{ opacity: 1, x: 0 }}}}
              transition={{{{ duration: 0.2, ease: "easeOut" }}}}
              className="max-w-xl mx-auto space-y-6"
            >
              {{activeStep === "identity" && (
                <div className="space-y-5">
                  <div>
                    <h2 className="text-lg font-semibold text-dark-900">Identity</h2>
                    <p className="text-sm text-dark-600 mt-1">Name and describe what this agent does.</p>
                  </div>
                  
                  <div className="space-y-4 bg-white p-5 rounded-2xl border border-dark-900/10 shadow-sm">
                    <div>
                      <label className="block text-xs font-semibold text-dark-900 mb-1.5">Agent Name</label>
                      <input
                        type="text"
                        value={{draft.name}}
                        onChange={{(e) => setDraft({{ ...draft, name: e.target.value }})}}
                        placeholder="e.g. Onboarding Sentinel"
                        className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 placeholder:text-dark-400 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all"
                        autoFocus
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-dark-900 mb-1.5">Short Description</label>
                      <input
                        type="text"
                        value={{draft.description}}
                        onChange={{(e) => setDraft({{ ...draft, description: e.target.value }})}}
                        placeholder="Briefly describe its purpose..."
                        className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 placeholder:text-dark-400 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all"
                      />
                    </div>
                  </div>
                </div>
              )}}

              {{activeStep === "trigger" && (
                <div className="space-y-5">
                  <div>
                    <h2 className="text-lg font-semibold text-dark-900">Trigger & Filters</h2>
                    <p className="text-sm text-dark-600 mt-1">When should this agent run and what sessions should it grab?</p>
                  </div>

                  <div className="bg-white p-5 rounded-2xl border border-dark-900/10 shadow-sm space-y-6">
                    <div>
                      <label className="block text-xs font-semibold text-dark-900 mb-2">Detection Mode</label>
                      <div className="flex rounded-xl border border-dark-900/10 overflow-hidden bg-vanilla-50 p-1 gap-1">
                        {{MODES.map((m) => (
                          <button
                            key={{m.value}}
                            onClick={{() => setDraft({{ ...draft, detectionMode: m.value }})}}
                            className={{`flex-1 px-3 py-2 text-xs font-semibold rounded-lg transition-all duration-200 ${{
                              draft.detectionMode === m.value
                                ? "bg-white text-dark-900 shadow-sm border border-dark-900/5"
                                : "text-dark-600 hover:text-dark-900 border border-transparent"
                            }}`}}
                          >
                            {{m.label}}
                          </button>
                        ))}}
                      </div>
                    </div>

                    {{draft.detectionMode === "event_centric" && (
                      <motion.div
                        initial={{{{ opacity: 0, height: 0 }}}}
                        animate={{{{ opacity: 1, height: "auto" }}}}
                        className="overflow-hidden"
                      >
                        <label className="block text-xs font-semibold text-dark-900 mb-1.5">Custom PostHog Event</label>
                        <input
                          type="text"
                          value={{draft.customEvent}}
                          onChange={{(e) => setDraft({{ ...draft, customEvent: e.target.value }})}}
                          placeholder="e.g. paid_onboarding"
                          className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 placeholder:text-dark-400 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all font-mono"
                        />
                      </motion.div>
                    )}}

                    <div className="pt-4 border-t border-dark-900/5">
                      <label className="block text-xs font-semibold text-dark-900 mb-3">Session Filters</label>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <div>
                          <label className="flex items-center gap-1.5 text-[11px] font-mono text-dark-600/70 mb-1.5">
                            <Globe className="w-3 h-3" /> Target URL
                          </label>
                          <input
                            type="text"
                            value={{draft.filters.visited_url ?? ""}}
                            onChange={{(e) =>
                              setDraft({{ ...draft, filters: {{ ...draft.filters, visited_url: e.target.value || undefined }} }})
                            }}
                            placeholder="/onboarding"
                            className="w-full px-3 py-1.5 border border-dark-900/10 rounded-lg text-sm text-dark-900 placeholder:text-dark-400 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all"
                          />
                        </div>
                        <div>
                          <label className="flex items-center gap-1.5 text-[11px] font-mono text-dark-600/70 mb-1.5">
                            <User className="w-3 h-3" /> Person / ID
                          </label>
                          <input
                            type="text"
                            value={{draft.filters.person_distinct_id ?? ""}}
                            onChange={{(e) =>
                              setDraft({{
                                ...draft,
                                filters: {{ ...draft.filters, person_distinct_id: e.target.value || undefined }},
                              }})
                            }}
                            placeholder="user@example.com"
                            className="w-full px-3 py-1.5 border border-dark-900/10 rounded-lg text-sm text-dark-900 placeholder:text-dark-400 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all"
                          />
                        </div>
                        <div>
                          <label className="flex items-center gap-1.5 text-[11px] font-mono text-dark-600/70 mb-1.5">
                            <Clock className="w-3 h-3" /> Min Duration (s)
                          </label>
                          <input
                            type="number"
                            value={{draft.filters.min_duration_seconds ?? ""}}
                            onChange={{(e) =>
                              setDraft({{
                                ...draft,
                                filters: {{
                                  ...draft.filters,
                                  min_duration_seconds: e.target.value ? Number(e.target.value) : undefined,
                                }},
                              }})
                            }}
                            placeholder="0"
                            className="w-full px-3 py-1.5 border border-dark-900/10 rounded-lg text-sm text-dark-900 placeholder:text-dark-400 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                          />
                        </div>
                        <div className="flex items-end pb-1">
                          <label className="flex items-center gap-2 cursor-pointer group">
                            <button
                              type="button"
                              role="switch"
                              aria-checked={{!!draft.filters.has_console_errors}}
                              onClick={{() =>
                                setDraft({{
                                  ...draft,
                                  filters: {{ ...draft.filters, has_console_errors: !draft.filters.has_console_errors || undefined }},
                                }})
                              }}
                              className={{`relative inline-flex h-5 w-9 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${{
                                draft.filters.has_console_errors ? "bg-sky-500" : "bg-dark-900/20 group-hover:bg-dark-900/30"
                              }}`}}
                            >
                              <span
                                className={{`pointer-events-none inline-block h-3.5 w-3.5 mt-[1px] ml-[1px] rounded-full bg-white shadow-sm transition-transform ${{
                                  draft.filters.has_console_errors ? "translate-x-[14px]" : "translate-x-0"
                                }}`}}
                              />
                            </button>
                            <span className="flex items-center gap-1.5 text-xs font-medium text-dark-900">
                              <AlertCircle className="w-3.5 h-3.5 text-dark-600/50" />
                              Errors only
                            </span>
                          </label>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              )}}

              {{activeStep === "instructions" && (
                <div className="space-y-5">
                  <div>
                    <h2 className="text-lg font-semibold text-dark-900">Instructions</h2>
                    <p className="text-sm text-dark-600 mt-1">What should the AI look for in these sessions?</p>
                  </div>
                  
                  <div className="bg-white p-5 rounded-2xl border border-dark-900/10 shadow-sm">
                    <textarea
                      value={{draft.prompt}}
                      onChange={{(e) => setDraft({{ ...draft, prompt: e.target.value }})}}
                      placeholder="e.g. Focus on the onboarding wizard. Look for users getting stuck on any step, forms that fail to submit..."
                      rows={{8}}
                      className="w-full px-3 py-3 border border-dark-900/10 rounded-xl text-sm text-dark-900 placeholder:text-dark-400 bg-vanilla-50/50 focus:bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all resize-none leading-relaxed"
                    />
                  </div>
                </div>
              )}}

              {{activeStep === "limits" && (
                <div className="space-y-5">
                  <div>
                    <h2 className="text-lg font-semibold text-dark-900">Limits & Schedule</h2>
                    <p className="text-sm text-dark-600 mt-1">Control budgets and automation.</p>
                  </div>

                  <div className="bg-white p-5 rounded-2xl border border-dark-900/10 shadow-sm space-y-6">
                    <div className="grid grid-cols-2 gap-4">
                      <div>
                        <label className="block text-xs font-semibold text-dark-900 mb-1.5">Sessions per run</label>
                        <input
                          type="number"
                          value={{draft.maxSessionsPerRun}}
                          onChange={{(e) => setDraft({{ ...draft, maxSessionsPerRun: Math.max(1, Number(e.target.value) || 1) }})}}
                          className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-semibold text-dark-900 mb-1.5">Monthly limit</label>
                        <input
                          type="number"
                          value={{draft.maxSessionsPerMonth}}
                          onChange={{(e) => setDraft({{ ...draft, maxSessionsPerMonth: Math.max(1, Number(e.target.value) || 1) }})}}
                          className="w-full px-3 py-2 border border-dark-900/10 rounded-xl text-sm text-dark-900 bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/20 focus:border-sky-500/50 transition-all [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                        />
                      </div>
                    </div>

                    <div className="pt-4 border-t border-dark-900/5 flex items-center justify-between">
                      <div>
                        <span className="text-sm font-semibold text-dark-900 block">Auto-schedule</span>
                        <span className="text-xs text-dark-600/70 mt-0.5 block">Run automatically in the background</span>
                      </div>
                      <button
                        type="button"
                        role="switch"
                        aria-checked={{draft.isScheduled}}
                        onClick={{() => setDraft({{ ...draft, isScheduled: !draft.isScheduled }})}}
                        className={{`relative inline-flex h-6 w-11 shrink-0 cursor-pointer rounded-full border-2 border-transparent transition-colors ${{
                          draft.isScheduled ? "bg-emerald-500" : "bg-dark-900/20 hover:bg-dark-900/30"
                        }}`}}
                      >
                        <span
                          className={{`pointer-events-none inline-block h-4 w-4 mt-[2px] ml-[2px] rounded-full bg-white shadow-sm transition-transform ${{
                            draft.isScheduled ? "translate-x-[18px]" : "translate-x-0"
                          }}`}}
                        />
                      </button>
                    </div>
                  </div>
                </div>
              )}}
            </motion.div>
          </div>

          <div className="px-8 py-5 border-t border-dark-900/10 bg-white flex items-center justify-between mt-auto z-10 relative">
            <div>
              {{activeStep !== "identity" && (
                <button
                  onClick={{() => {{
                    const currentIndex = STEPS.findIndex(s => s.id === activeStep);
                    setActiveStep(STEPS[currentIndex - 1].id);
                  }}}}
                  className="px-4 py-2 text-dark-600 text-sm font-semibold rounded-xl hover:bg-vanilla-100 transition-colors"
                >
                  Back
                </button>
              )}}
            </div>
            
            <div className="flex items-center gap-3">
              {{activeStep === "limits" ? (
                <button
                  onClick={{onSave}}
                  disabled={{!draft.name.trim()}}
                  className="px-6 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-dark-900/90 disabled:opacity-40 disabled:cursor-not-allowed transition-transform duration-150 ease-out shadow-sm active:scale-[0.97]"
                >
                  {save_button_text}
                </button>
              ) : (
                <button
                  onClick={{() => {{
                    const currentIndex = STEPS.findIndex(s => s.id === activeStep);
                    setActiveStep(STEPS[currentIndex + 1].id);
                  }}}}
                  className="px-5 py-2 bg-dark-900 text-white text-sm font-semibold rounded-xl hover:bg-dark-900/90 flex items-center gap-2 transition-transform duration-150 ease-out shadow-sm active:scale-[0.97]"
                >
                  Next <ChevronRight className="w-4 h-4" />
                </button>
              )}}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}}
"""

def fix_file(path, func_name, mode_prop, mode_type, modal_title, save_button_text):
    with open(path, 'r') as f:
        content = f.read()

    new_modal = modal_code_template.format(
        func_name=func_name,
        mode_prop=mode_prop,
        mode_type=mode_type,
        modal_title=modal_title,
        save_button_text=save_button_text
    )
    
    # Replace the existing modal
    content = re.sub(rf'function {func_name}\(\{{.*?^\}}', new_modal, content, flags=re.MULTILINE | re.DOTALL)
    
    with open(path, 'w') as f:
        f.write(content)

fix_file(
    '/Users/facundolopezscala/coding-repos/flick-app/flick/frontend/src/app/dashboard/watchers/page.tsx',
    'CreateEditModal',
    'mode,',
    'mode: "create" | "edit";\n ',
    '{mode === "create" ? "New Watcher" : "Edit Watcher"}',
    '{mode === "create" ? "Deploy Watcher" : "Save Changes"}'
)

fix_file(
    '/Users/facundolopezscala/coding-repos/flick-app/flick/frontend/src/app/dashboard/watchers/[id]/page.tsx',
    'EditModal',
    '',
    '',
    'Edit Watcher',
    'Save Changes'
)
print("Files rewritten successfully.")
