import { spawn } from "node:child_process";
import { isAbsolute } from "node:path";
import { check, readBundle, projectCandidate, sourceIdentity, ReviewError } from "./b-review-model.ts";
import type { FreshnessCheck } from "./b-review-generation.ts";
export function executableFreshness(executable: string, sourceRoot: string): FreshnessCheck {
  check(isAbsolute(executable) && isAbsolute(sourceRoot), "EXPLICIT_ABSOLUTE_SOURCE_REQUIRED");
  return async (id, projection, identity) => {
    const child = spawn(executable, ["--source-root", sourceRoot], { windowsHide: true, stdio: ["ignore", "pipe", "ignore"] });
    const exited = new Promise<number | null>((resolve) => { child.once("exit", resolve); child.once("error", () => resolve(null)); });
    const timeout = setTimeout(() => child.kill(), 15000);
    try { const [bundle, code] = await Promise.all([readBundle(child.stdout), exited]); check(code === 0, "SOURCE_RECHECK_FAILED");
      return JSON.stringify(projectCandidate(bundle, id, identity.material_mode)) === JSON.stringify(projection)
        && JSON.stringify(sourceIdentity(bundle, id, identity.material_mode)) === JSON.stringify(identity);
    } catch { child.kill(); throw new ReviewError("SOURCE_RECHECK_FAILED"); } finally { clearTimeout(timeout); }
  };
}
