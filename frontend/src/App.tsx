import { Terminal, Shield, Activity, Cpu } from "lucide-react";

export default function App(): JSX.Element {
  return (
    <div className="min-h-screen bg-surface-base text-gray-100 flex flex-col">
      {/* Top Bar */}
      <header className="h-16 border-b border-surface-border px-6 flex items-center justify-between bg-surface-card/60 backdrop-blur-md">
        <div className="flex items-center space-x-3">
          <div className="w-8 h-8 rounded-lg bg-brand-600 flex items-center justify-center text-white shadow-lg shadow-brand-600/30">
            <Cpu className="w-5 h-5" />
          </div>
          <div>
            <h1 className="text-base font-semibold text-white tracking-wide">
              Agentic AI Operations Platform
            </h1>
            <p className="text-xs text-gray-400">
              Multi-Source LangGraph Infrastructure
            </p>
          </div>
        </div>

        <div className="flex items-center space-x-4 text-xs">
          <div className="flex items-center space-x-2 px-3 py-1.5 rounded-full bg-surface-card border border-surface-border text-gray-300">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>
            <span>FastAPI: Ready</span>
          </div>
          <div className="flex items-center space-x-2 px-3 py-1.5 rounded-full bg-surface-card border border-surface-border text-gray-300">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse"></span>
            <span>Qwen2.5-Coder: Local</span>
          </div>
        </div>
      </header>

      {/* Main Content Area */}
      <main className="flex-1 p-8 max-w-7xl mx-auto w-full flex flex-col items-center justify-center text-center">
        <div className="p-8 rounded-2xl bg-surface-card border border-surface-border max-w-xl w-full shadow-2xl">
          <div className="w-12 h-12 mx-auto rounded-xl bg-brand-500/10 border border-brand-500/20 text-brand-500 flex items-center justify-center mb-4">
            <Activity className="w-6 h-6" />
          </div>
          <h2 className="text-lg font-semibold text-white mb-2">
            Foundation Ready (Task 4.1)
          </h2>
          <p className="text-sm text-gray-400 mb-6 leading-relaxed">
            Vite, React 18, TypeScript, and TailwindCSS are properly configured.
            Ready to integrate REST services and Server-Sent Events (SSE) stream.
          </p>
          <div className="grid grid-cols-2 gap-3 text-left">
            <div className="p-3 rounded-lg bg-surface-base border border-surface-border">
              <div className="flex items-center space-x-2 text-xs text-gray-300 mb-1">
                <Terminal className="w-4 h-4 text-brand-500" />
                <span className="font-medium">Streaming Engine</span>
              </div>
              <p className="text-xs text-gray-500">SSE /api/agent/stream</p>
            </div>
            <div className="p-3 rounded-lg bg-surface-base border border-surface-border">
              <div className="flex items-center space-x-2 text-xs text-gray-300 mb-1">
                <Shield className="w-4 h-4 text-emerald-400" />
                <span className="font-medium">Data Guard</span>
              </div>
              <p className="text-xs text-gray-500">Audit & Rule Validation</p>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
