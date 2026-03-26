import re

with open('frontend/src/app/dashboard/page.tsx', 'r') as f:
    content = f.read()

# Remove PostHogFilters interface and hasActivePostHogFilters function
content = re.sub(r'// ---------------------------------------------------------------------------\n// PostHog filter types\n// ---------------------------------------------------------------------------\n\ninterface PostHogFilters \{.*?\}\n\nfunction hasActivePostHogFilters\(f: PostHogFilters\): boolean \{\n  return !!\(.*?\);\n\}\n\n', '', content, flags=re.DOTALL)

# Remove Search from lucide-react imports if present
content = re.sub(r'\s*Search,\n', '\n', content)

# Remove state variables
content = re.sub(r'  const \[showExecutionModeMenu, setShowExecutionModeMenu\] = useState\(false\);\n', '', content)
content = re.sub(r'  const \[showPostHogFilters, setShowPostHogFilters\] = useState\(false\);\n', '', content)
content = re.sub(r'  const \[executionModeFilter, setExecutionModeFilter\] = useState<string>\("all"\);\n', '', content)
content = re.sub(r'  // PostHog filters\n  const \[phFilters, setPhFilters\] = useState<PostHogFilters>\(\{\}\);\n  const \[eventSearch, setEventSearch\] = useState\(""\);\n\n', '', content)

# Remove refs
content = re.sub(r'  const executionModeRef = useRef<HTMLDivElement>\(null\);\n', '', content)
content = re.sub(r'  const phFilterRef = useRef<HTMLDivElement>\(null\);\n', '', content)

# Remove from handleClickOutside
content = re.sub(r'      if \(executionModeRef\.current && !executionModeRef\.current\.contains\(event\.target as Node\)\) \{\n        setShowExecutionModeMenu\(false\);\n      \}\n', '', content)
content = re.sub(r'      if \(phFilterRef\.current && !phFilterRef\.current\.contains\(event\.target as Node\)\) \{\n        setShowPostHogFilters\(false\);\n      \}\n', '', content)

# Update reset selection effect dependencies
content = re.sub(r'  \}, \[project\?\.id, executionModeFilter, timeRange\]\);', '  }, [project?.id, timeRange]);', content)

# Remove eventDefs query
content = re.sub(r'  // Fetch PostHog event definitions for the filter dropdown\n  const \{ data: eventDefs \} = useQuery\(\{\n    queryKey: \["posthog-events", project\?\.id, eventSearch\],\n    queryFn: \(\) => projects\.getPostHogEventDefinitions\(project!\.id, eventSearch \|\| undefined, 30\),\n    enabled: !!project\?\.id && isAuthenticated && showPostHogFilters,\n  \}\);\n\n', '', content)

# Update reports query to use "all" instead of executionModeFilter
content = re.sub(r'queryKey: \["pattern-reports", project\?\.id, executionModeFilter, timeRange\]', 'queryKey: ["pattern-reports", project?.id, "all", timeRange]', content)
content = re.sub(r'queryFn: \(\) => eventAnalysis\.patterns\(project!\.id, executionModeFilter, timeRange\)', 'queryFn: () => eventAnalysis.patterns(project!.id, "all", timeRange)', content)

# Remove hasPhFilters usage and selectedReport query filtering logic
content = re.sub(r'  const hasPhFilters = hasActivePostHogFilters\(phFilters\);\n\n', '', content)

# Simplify selectedReport query
selected_report_orig = r'''  // Fetch selected report detail — use filtered endpoint when PostHog filters active
  const \{ data: selectedReport, isLoading: reportLoading \} = useQuery\(\{
    queryKey: \["pattern-report", project\?\.id, selectedReportId, hasPhFilters \? phFilters : null, timeRange\],
    queryFn: \(\) => \{
      if \(hasPhFilters\) \{
        return eventAnalysis\.getFilteredPattern\(project!\.id, selectedReportId!, \{
          \.\.\.phFilters,
          period: timeRange,
        \}\);
      \}
      return eventAnalysis\.getPattern\(project!\.id, selectedReportId!\);
    \},
    enabled: !!project\?\.id && !!selectedReportId && isAuthenticated,
  \}\);'''
selected_report_new = '''  // Fetch selected report detail
  const { data: selectedReport, isLoading: reportLoading } = useQuery({
    queryKey: ["pattern-report", project?.id, selectedReportId, timeRange],
    queryFn: () => eventAnalysis.getPattern(project!.id, selectedReportId!),
    enabled: !!project?.id && !!selectedReportId && isAuthenticated,
  });'''
content = re.sub(selected_report_orig, selected_report_new, content)

# Simplify raReport query
ra_report_orig = r'''  const \{ data: raReport \} = useQuery\(\{
    queryKey: \["pattern-report", project\?\.id, raReportId, hasPhFilters \? phFilters : null, timeRange\],
    queryFn: \(\) => \{
      if \(hasPhFilters\) \{
        return eventAnalysis\.getFilteredPattern\(project!\.id, raReportId!, \{
          \.\.\.phFilters,
          period: timeRange,
        \}\);
      \}
      return eventAnalysis\.getPattern\(project!\.id, raReportId!\);
    \},
    enabled:
      !!project\?\.id &&
      !!raReportId &&
      raReportId !== selectedReportId &&
      isAuthenticated,
  \}\);'''
ra_report_new = '''  const { data: raReport } = useQuery({
    queryKey: ["pattern-report", project?.id, raReportId, timeRange],
    queryFn: () => eventAnalysis.getPattern(project!.id, raReportId!),
    enabled:
      !!project?.id &&
      !!raReportId &&
      raReportId !== selectedReportId &&
      isAuthenticated,
  });'''
content = re.sub(ra_report_orig, ra_report_new, content)

# Update closeAllMenus
content = re.sub(r'    setShowExecutionModeMenu\(false\);\n', '', content)

# UI Elements to remove (they are quite large so I'll write regexes to cut them out)
# Remove executionModeRef block
content = re.sub(r'              \{/\* Execution mode \*/\}.*?(?=              <div className="relative" ref=\{severityRef\})', '', content, flags=re.DOTALL)

# Remove setShowExecutionModeMenu(false); from other buttons
content = re.sub(r'\s*setShowExecutionModeMenu\(false\);\n', '\n', content)

# Remove PostHog filters UI
content = re.sub(r'              \{/\* PostHog filters \*/\}.*?(?=            </div>\n\n            \{/\* Tables Area \*/\})', '', content, flags=re.DOTALL)


with open('frontend/src/app/dashboard/page.tsx', 'w') as f:
    f.write(content)

print("done")
