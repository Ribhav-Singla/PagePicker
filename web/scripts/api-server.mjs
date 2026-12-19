// Starts the Python API (api/index.py) for local development on API_PORT (default 5328).
// Uses the project venv one folder up (../venv), or PYTHON_BIN if set.
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const venvPython = path.resolve(
  web,
  "..",
  process.platform === "win32" ? "venv/Scripts/python.exe" : "venv/bin/python",
);
const python = process.env.PYTHON_BIN ?? (existsSync(venvPython) ? venvPython : "python");

const child = spawn(python, [path.join(web, "api", "index.py")], {
  cwd: web,
  stdio: "inherit",
  env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1", PYTHONDONTWRITEBYTECODE: "1" },
});
child.on("exit", (code) => process.exit(code ?? 0));
for (const sig of ["SIGINT", "SIGTERM"]) process.on(sig, () => child.kill(sig));
