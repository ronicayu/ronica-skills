import { problemOf } from "@/lib/api";
import { s } from "@/strings";

// The line of a banner when the server cannot read Taskgraph: what is wrong, then the server's own sentence (it names no path).
export function problemText(error: Error | null): string | null {
  const problem = problemOf(error);
  return problem ? `${s.error[problem.error as "tg_too_old"]}. ${problem.message}` : null;
}
