import { ReactNode } from "react";
import { PlayCircle, ShieldAlert, FileText } from "lucide-react";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-screen bg-white">
      {/* Left Side: Branding (Hidden on mobile) */}
      <div className="hidden lg:flex flex-col w-[45%] bg-vanilla-200 border-r border-dark-900/10 relative overflow-hidden">
        <div className="p-10 relative z-20">
          <a href="/" className="flex items-center gap-2 group">
            <img src="/flick-new-logo.svg" alt="Bugster Logo" className="h-10 md:h-12 w-auto transition-transform group-hover:scale-105" />
          </a>
        </div>

        <div className="flex-1 flex flex-col justify-center px-16 relative z-20 -mt-20">
          <h1 className="font-mono text-4xl font-medium tracking-tight text-dark-900 leading-tight uppercase mb-6 max-w-lg">
            Every bug your users hit. Found automatically.
          </h1>
          <p className="text-dark-600 font-sans text-lg mb-10 max-w-md leading-relaxed">
            Use AI to analyze session replays and detect silent errors, UX friction, and broken flows before your users report them.
          </p>

          <div className="space-y-6">
            <div className="flex items-start gap-4">
              <PlayCircle className="w-6 h-6 text-sky-500 shrink-0 mt-0.5" />
              <p className="text-dark-900 font-sans text-sm font-medium leading-relaxed max-w-sm">
                Connect your session replay tool and start analyzing immediately. No SDK, no code changes.
              </p>
            </div>
            <div className="flex items-start gap-4">
              <ShieldAlert className="w-6 h-6 text-sky-500 shrink-0 mt-0.5" />
              <p className="text-dark-900 font-sans text-sm font-medium leading-relaxed max-w-sm">
                Catch silent issues, unresponsive buttons, and flows that break on specific devices.
              </p>
            </div>
            <div className="flex items-start gap-4">
              <FileText className="w-6 h-6 text-sky-500 shrink-0 mt-0.5" />
              <p className="text-dark-900 font-sans text-sm font-medium leading-relaxed max-w-sm">
                Deliver detailed bug reports with reproduction steps directly to Slack and Linear.
              </p>
            </div>
          </div>
        </div>

        {/* Background Chameleon */}
        <div className="pointer-events-none absolute bottom-0 left-0 w-full h-[600px] z-10 overflow-hidden">
          <img
            src="/Character_2_shadow.svg"
            alt=""
            className="absolute bottom-0 left-0 w-[110%] max-w-none h-auto object-contain mix-blend-multiply"
            aria-hidden="true"
          />
        </div>
      </div>

      {/* Right Side: Auth Form */}
      <div className="flex-1 flex flex-col items-center justify-center p-6 sm:p-12 relative bg-white">
        <div className="absolute top-6 left-6 lg:hidden z-20">
          <a href="/" className="flex items-center gap-2 group">
            <img src="/flick-new-logo.svg" alt="Bugster Logo" className="h-8 w-auto" />
          </a>
        </div>
        <div className="w-full max-w-[400px]">
          {children}
        </div>
      </div>
    </div>
  );
}
