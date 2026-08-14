#!/usr/bin/env bun
import { spawn } from 'node:child_process';
import process from 'node:process';

const children = [
  {
    name: 'api',
    command: 'bun',
    args: ['run', 'api'],
  },
  {
    name: 'ui',
    command: 'bun',
    args: ['run', 'dev:ui'],
    env: {
      CHOKIDAR_USEPOLLING: '1',
      CHOKIDAR_INTERVAL: '250',
    },
  },
];

const running = new Set();
let stopping = false;

for (const childDef of children) {
  const child = spawn(childDef.command, childDef.args, {
    stdio: 'inherit',
    env: {
      ...process.env,
      ...childDef.env,
    },
  });
  child.name = childDef.name;
  running.add(child);
  child.on('exit', (code, signal) => {
    running.delete(child);
    if (!stopping) {
      console.error(`[${childDef.name}] exited code=${code ?? '-'} signal=${signal ?? '-'}`);
      stopAll(code ?? 1);
    }
  });
}

process.on('SIGINT', () => stopAll(0));
process.on('SIGTERM', () => stopAll(0));

function stopAll(exitCode) {
  if (stopping) return;
  stopping = true;
  for (const child of running) child.kill('SIGINT');
  setTimeout(() => {
    for (const child of running) child.kill('SIGTERM');
  }, 1500).unref();
  setTimeout(() => {
    for (const child of running) child.kill('SIGKILL');
    process.exit(exitCode);
  }, 3500).unref();
  const timer = setInterval(() => {
    if (running.size === 0) {
      clearInterval(timer);
      process.exit(exitCode);
    }
  }, 100);
}
