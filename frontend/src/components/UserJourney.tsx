interface Step {
  action?: string;
  page?: string;
  timestamp?: string;
  [key: string]: any;
}

export function UserJourney({ steps }: { steps: (string | Step)[] }) {
  return (
    <div className="relative pt-2">
      <div className="absolute left-[11px] top-4 bottom-2 w-px bg-dark-900/10" />
      <ol className="space-y-4">
        {steps.map((step, i) => {
          const isString = typeof step === "string";
          const label = isString ? step : step.action || step.page || JSON.stringify(step);
          return (
            <li key={i} className="relative pl-8">
              <div
                className={`absolute left-1.5 top-1.5 w-3 h-3 rounded-full border-[1.5px] ${
                  i === steps.length - 1
                    ? "bg-red-500 border-red-500 shadow-[0_0_0_2px_rgba(239,68,68,0.2)]"
                    : "bg-white border-dark-900/20"
                }`}
              />
              <p className="text-sm font-medium font-sans text-dark-900 leading-snug">{label}</p>
              {!isString && step.timestamp && (
                <span className="text-[11px] font-mono font-medium text-dark-600 mt-1 block">{step.timestamp}</span>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
