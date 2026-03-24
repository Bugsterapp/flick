export default function SessionDetailLoading() {
  return (
    <div className="h-screen flex flex-col bg-vanilla-100 overflow-hidden animate-pulse">
      {/* Header skeleton */}
      <div className="flex items-center justify-between h-16 px-6 border-b border-dark-900/10 bg-white shrink-0">
        <div className="flex items-center gap-4">
          <div className="h-5 w-28 bg-dark-900/10 rounded-lg" />
          <div className="w-px h-4 bg-dark-900/10" />
          <div className="flex items-center gap-3">
            <div className="h-5 w-16 bg-dark-900/5 rounded-lg" />
            <div className="h-5 w-20 bg-dark-900/5 rounded-lg" />
            <div className="h-5 w-48 bg-dark-900/8 rounded-lg" />
          </div>
        </div>
        <div className="flex items-center gap-2">
          <div className="h-7 w-16 bg-dark-900/5 rounded-lg" />
          <div className="h-8 w-20 bg-dark-900/5 rounded-lg" />
        </div>
      </div>

      {/* Two-column layout */}
      <div className="flex-1 flex overflow-hidden">
        {/* Left: Video + Context */}
        <div className="flex-[6] overflow-y-auto bg-vanilla-100 p-6 lg:p-10">
          <div className="w-full bg-white border border-dark-900/10 rounded-2xl shadow-sm overflow-hidden">
            {/* Video placeholder */}
            <div className="w-full bg-[#1A1A1A] aspect-video" />
            {/* Metadata bar */}
            <div className="flex items-center justify-between px-5 py-3 border-t border-dark-900/10 bg-white">
              <div className="h-7 w-28 bg-dark-900/5 rounded-lg" />
              <div className="h-5 w-32 bg-dark-900/5 rounded-lg" />
            </div>
            {/* Context tabs */}
            <div className="border-t border-dark-900/10">
              <div className="flex items-center border-b border-dark-900/10 bg-[#FAFAFA] gap-1 px-1">
                <div className="h-5 w-20 bg-dark-900/5 rounded my-2.5 mx-3" />
                <div className="h-5 w-20 bg-dark-900/5 rounded my-2.5 mx-3" />
                <div className="h-5 w-20 bg-dark-900/5 rounded my-2.5 mx-3" />
              </div>
              <div className="bg-[#FAFAFA] p-5">
                <div className="grid grid-cols-2 lg:grid-cols-4 gap-6">
                  {Array.from({ length: 4 }).map((_, i) => (
                    <div key={i}>
                      <div className="h-3 w-14 bg-dark-900/10 rounded mb-2" />
                      <div className="h-4 w-24 bg-dark-900/8 rounded" />
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Right: Detail panel */}
        <div className="flex-[4] border-l border-dark-900/10 bg-white flex flex-col overflow-hidden">
          {/* Tab bar */}
          <div className="flex items-center border-b border-dark-900/10 shrink-0 gap-1 px-1">
            <div className="h-5 w-24 bg-dark-900/5 rounded my-3 mx-3" />
            <div className="h-5 w-20 bg-dark-900/5 rounded my-3 mx-3" />
            <div className="h-5 w-20 bg-dark-900/5 rounded my-3 mx-3" />
          </div>
          {/* Content */}
          <div className="flex-1 overflow-y-auto p-6 lg:p-10 space-y-10">
            <div>
              <div className="h-4 w-28 bg-dark-900/10 rounded mb-3" />
              <div className="space-y-2">
                <div className="h-3 w-full bg-dark-900/5 rounded" />
                <div className="h-3 w-4/5 bg-dark-900/5 rounded" />
                <div className="h-3 w-3/5 bg-dark-900/5 rounded" />
              </div>
            </div>
            <div>
              <div className="h-4 w-32 bg-dark-900/10 rounded mb-3" />
              <div className="h-16 w-full bg-dark-900/5 rounded-lg" />
            </div>
            <div>
              <div className="h-4 w-28 bg-dark-900/10 rounded mb-3" />
              <div className="space-y-2">
                {Array.from({ length: 3 }).map((_, i) => (
                  <div key={i} className="h-8 w-full bg-dark-900/5 rounded-lg" />
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
