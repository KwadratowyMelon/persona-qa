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
    return JSON.parse(fs.readFileSync(cfgPath, "utf8")).app || {};
  } catch {
    return {};
  }
}

function commandExists(cmd) {
  const probe = isWin ? "where" : "which";
  return spawnSync(probe, [cmd], { stdio: "ignore" }).status === 0;
}

function detectBrowser() {
  if (process.env.QA_BROWSER) return process.env.QA_BROWSER;
  if (isWin) return "msedge";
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
const browser = detectBrowser();
const testIdAttr = appCfg.test_id_attribute || "data-testid";
const viewport = appCfg.viewport || "1600x1000";

// Pinned: @latest would run whatever was published most recently on every start.
const mcpArgs = ["-y", `@playwright/mcp@${process.env.QA_PLAYWRIGHT_MCP_VERSION || "0.0.87"}`];
if (passthrough.length > 0) {
  mcpArgs.push(...passthrough);
} else {
  if (!headed) mcpArgs.push("--headless");
  mcpArgs.push("--isolated");
  if (browser) mcpArgs.push("--browser", browser);
  mcpArgs.push(
    "--caps", "vision,pdf",
    "--test-id-attribute", testIdAttr,
    "--viewport-size", viewport,
    "--timeout-navigation", "180000",
    "--timeout-action", "15000",
    "--output-dir", path.join("qa", "local", "playwright-mcp")
  );
}

const child = isWin
  ? spawn("cmd.exe", ["/d", "/s", "/c", "npx", ...mcpArgs], { stdio: "inherit" })
  : spawn("npx", mcpArgs, { stdio: "inherit" });

for (const sig of ["SIGINT", "SIGTERM"]) {
  process.on(sig, () => {
    if (!child.killed) child.kill(sig);
  });
}

child.on("exit", (code, signal) => {
  if (signal) process.kill(process.pid, signal);
  process.exit(code ?? 0);
});
