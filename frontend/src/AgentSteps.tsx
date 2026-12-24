import { nowText, stepLines, stepSummary } from './agentSteps';

// The work behind an answer. While it goes on, every finished step stays in view with the one it is
// busy with; afterwards they fold into a single line that can be opened again.
export default function AgentSteps({ run, working }: { run: any; working: boolean }) {
  const lines = stepLines(run);
  const list = lines.length > 0 && (
    <ol className="agent-steps">
      {lines.map((line) => (
        <li key={line.step} data-ok={line.ok}>
          {line.text}
          {line.detail && <small>{line.detail}</small>}
        </li>
      ))}
    </ol>
  );
  if (working)
    return (
      <div className="agent-work" role="status">
        {list}
        <p className="agent-now">{nowText(run)}</p>
      </div>
    );
  if (!list) return null;
  // One step is already a single line.
  if (lines.length === 1) return <div className="agent-work">{list}</div>;
  return (
    <details className="agent-work">
      <summary>{stepSummary(run)}</summary>
      {list}
    </details>
  );
}
