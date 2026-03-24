export default function DashboardLoading() {
  return (
    <div className="flex flex-col h-full overflow-hidden bg-vanilla-100 animate-pulse">
      {/* Header skeleton */}
      <div className="shrink-0 flex items-center justify-between px-6 md:px-10 py-5 bg-white border-b border-dark-900/10">
        <div>
          <div className="h-6 w-40 bg-dark-900/10 rounded-lg" />
          <div className="h-4 w-72 bg-dark-900/5 rounded-lg mt-2" />
        </div>
      </div>

      {/* Toolbar skeleton */}
      <div className="shrink-0 flex items-center gap-3 px-6 md:px-10 py-3 bg-white border-b border-dark-900/10">
        <div className="h-8 w-28 bg-dark-900/5 rounded-lg" />
        <div className="h-8 w-24 bg-dark-900/5 rounded-lg" />
      </div>

      {/* Table skeleton */}
      <div className="flex-1 overflow-auto p-6 md:p-10">
        <div className="max-w-[1400px] mx-auto w-full">
          <div className="bg-white border border-dark-900/10 rounded-xl shadow-sm overflow-hidden">
            {/* Table header */}
            <div className="grid grid-cols-[1fr_100px_120px_60px_24px] gap-4 items-center px-4 py-2.5 border-b border-dark-900/10 bg-[#FAFAFA]">
              <div className="h-3 w-16 bg-dark-900/10 rounded ml-2" />
              <div className="h-3 w-14 bg-dark-900/10 rounded mx-auto" />
              <div className="h-3 w-18 bg-dark-900/10 rounded mx-auto" />
              <div className="h-3 w-10 bg-dark-900/10 rounded mx-auto" />
              <div className="w-6" />
            </div>
            {/* Rows */}
            {Array.from({ length: 5 }).map((_, i) => (
              <div
                key={i}
                className="grid grid-cols-[1fr_100px_120px_60px_24px] gap-4 items-center px-4 py-3 border-b border-dark-900/5 last:border-0"
              >
                <div className="pl-2 space-y-1.5">
                  <div className="h-4 bg-dark-900/8 rounded-lg" style={{ width: `${60 + i * 5}%` }} />
                  <div className="h-3 bg-dark-900/5 rounded-lg" style={{ width: `${40 + i * 8}%` }} />
                </div>
                <div className="flex justify-center">
                  <div className="h-5 w-16 bg-dark-900/5 rounded-lg" />
                </div>
                <div className="flex justify-center">
                  <div className="h-5 w-20 bg-dark-900/5 rounded-lg" />
                </div>
                <div className="flex justify-center">
                  <div className="h-4 w-6 bg-dark-900/5 rounded" />
                </div>
                <div className="flex justify-end">
                  <div className="h-4 w-4 bg-dark-900/5 rounded" />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
