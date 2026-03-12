interface Step {
  action?: string;
  page?: string;
  timestamp?: string;
  [key: string]: any;
}

export function UserJourney({ steps }: { steps: (string | Step)[] }) {
  return (
    <div className="relative">
      <div className="absolute left-3 top-2 bottom-2 w-px bg-gray-200" />
      <ol className="space-y-3">
        {steps.map((step, i) => {
          const isString = typeof step === "string";
          const label = isString ? step : step.action || step.page || JSON.stringify(step);
          return (
            <li key={i} className="relative pl-8">
              <div
                className={`absolute left-1.5 top-1.5 w-3 h-3 rounded-full border-2 ${
                  i === steps.length - 1
                    ? "bg-red-500 border-red-500"
                    : "bg-white border-gray-300"
                }`}
              />
              <p className="text-sm text-gray-700 leading-snug">{label}</p>
              {!isString && step.timestamp && (
                <span className="text-xs text-gray-400">{step.timestamp}</span>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
