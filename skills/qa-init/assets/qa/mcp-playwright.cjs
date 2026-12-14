#!/usr/bin/env node
"use strict";

/**
 * Cross-platform Playwright MCP stdio launcher for Windows, macOS, and Linux.
 * Automatically reads test_id_attribute and viewport from qa/qa.config.json.
 */
const { spawn, spawnSync } = require("child_process");
const fs = require("fs");
const path = require("path");

const isWin = process.platform === "win32";
const isMac = process.platform === "darwin";

function loadAppConfig() {
  const cfgPath = path.join(__dirname, "qa.config.json");
  if (!fs.existsSync(cfgPath)) return {};
  try {
    return JSON.parse(fs.readFileSync(cfgPath, "utf8").replace(/^\uFEFF/, "")).app || {};
  } catch {
    return {};
  }
}

function commandExists(cmd) {
  const probe = isWin ? "where" : "which";
  return spawnSync(probe, [cmd], { stdio: "ignore" }).status === 0;
}

// Returns "" when no system Chrome/Edge exists; the caller then uses Playwright's own Chromium.
function detectBrowser() {
  if (process.env.QA_BROWSER) return process.env.QA_BROWSER;
  if (isWin) {
    // Edge is not on every Windows machine, and Chrome may sit under Program Files (x86).
    const roots = [process.env.LOCALAPPDATA, process.env.ProgramFiles, process.env["ProgramFiles(x86)"]].filter(Boolean);
    const has = (rel) => roots.some((r) => fs.existsSync(path.join(r, rel)));
    if (has("Google\\Chrome\\Application\\chrome.exe")) return "chrome";
    if (has("Microsoft\\Edge\\Application\\msedge.exe")) return "msedge";
    return "";
  }
  if (isMac) {
    if (fs.existsSync("/Applications/Google Chrome.app")) return "chrome";
    if (fs.existsSync("/Applications/Microsoft Edge.app")) return "msedge";
    return "";
  }
  if (commandExists("google-chrome") || commandExists("google-chrome-stable")) return "chrome";
  if (commandExists("microsoft-edge") || commandExists("microsoft-edge-stable")) return "msedge";
  return "";
}

const appCfg = loadAppConfig();
const headed = process.env.QA_HEADED === "1" || process.argv.includes("--headed");
const passthrough = process.argv.slice(2).filter((a) => a !== "--headed");
const browser = detectBrowser() || "chromium";
const testIdAttr = appCfg.test_id_attribute || "data-testid";
const viewport = appCfg.viewport || "1600x1000";
// The tools that take a `filename` write page-controlled text anywhere in the server's workspace, by default the
// whole repo, e.g. a response body over qa/qa_cli.py. --ignore-roots makes this folder the workspace instead.
const runsDir = path.join(__dirname, "local", "runs");
fs.mkdirSync(runsDir, { recursive: true });

// Pinned: @latest would run whatever was published most recently on every start.
const mcpPkg = `@playwright/mcp@${process.env.QA_PLAYWRIGHT_MCP_VERSION || "0.0.87"}`;
const mcpArgs = ["-y", mcpPkg];

function npx(args, stdio) {
  const opts = { stdio, cwd: runsDir };
  return isWin ? spawn("cmd.exe", ["/d", "/s", "/c", "npx", ...args], opts) : spawn("npx", args, opts);
}
if (passthrough.length > 0) {
  mcpArgs.push(...passthrough);
} else {
  if (!headed) mcpArgs.push("--headless");
  mcpArgs.push("--isolated");
  mcpArgs.push("--browser", browser);
  mcpArgs.push(
    "--caps", "vision,pdf",
    "--test-id-attribute", testIdAttr,
    "--viewport-size", viewport,
    "--timeout-navigation", "180000",
    "--timeout-action", "15000",
    "--ignore-roots",
    "--file-paths", "absolute",
    "--output-dir", path.join(__dirname, "local", "playwright-mcp")
  );
}

function start() {
  const child = npx(mcpArgs, "inherit");
  for (const sig of ["SIGINT", "SIGTERM"]) {
    process.on(sig, () => {
      if (!child.killed) child.kill(sig);
    });
  }
  child.on("exit", (code, signal) => {
    if (signal) process.kill(process.pid, signal);
    process.exit(code ?? 0);
  });
}

if (browser === "chromium" && passthrough.length === 0) {
  // No system Chrome/Edge: make sure the Chromium matching the pinned MCP's Playwright is installed
  // (a no-op when it already is). Its output goes to stderr: stdout is the MCP protocol channel.
  npx(["-y", "-p", mcpPkg, "playwright", "install", "chromium"], ["ignore", 2, 2]).on("exit", start);
} else {
  start();
}
