export function LiveOffline() {
  return (
    <div className="mt-4 rounded-lg border border-line bg-panel p-8 text-sm text-faint">
      <div className="mb-1 font-medium text-zinc-200">Live engine offline</div>
      <p>Live EV runs on your machine on game nights: <code className="text-amber-400">python -m edge.live_run_cli</code>,
        then open this dashboard locally (<code>npm run dev</code>). The deployed site always shows this state.</p>
    </div>
  );
}
