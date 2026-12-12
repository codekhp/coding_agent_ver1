/**
 * Node.js 실행 환경을 제공하는 MCP(Model Context Protocol) 서버.
 *
 * 외부 패키지 없이 Node.js 표준 라이브러리만으로 동작합니다.
 * 이 프로젝트의 MCP 클라이언트(agent/mcp/client.py)와 동일한 규격을 따릅니다.
 *
 * 프로토콜: 줄바꿈으로 구분된 JSON-RPC 2.0 메시지 (stdio)
 * 지원 메서드:
 *   - initialize
 *   - notifications/initialized (알림, 응답 없음)
 *   - ping
 *   - tools/list, tools/call
 *   - resources/list, resources/read
 *
 * 실행:
 *   node node_mcp/server.js
 *
 * 주의: stdout은 프로토콜 전용이므로 로그는 반드시 stderr로 출력합니다.
 * 보안: 코드는 이 서버가 속한 프로젝트(작업 공간) 안에서만 실행되며,
 *       cwd/파일 경로는 작업 공간 밖을 벗어날 수 없습니다.
 */
'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');
const readline = require('readline');
const { spawn, spawnSync } = require('child_process');

const PROTOCOL_VERSION = '2024-11-05';
const SERVER_NAME = 'node-mcp';
const SERVER_VERSION = '0.1.0';

const DEFAULT_TIMEOUT = 30;
const MAX_TIMEOUT = 300;
const MAX_OUTPUT_CHARS = 18000;

// 작업 공간: 환경 변수 NODE_MCP_WORKSPACE가 있으면 그 경로, 없으면
// 이 파일이 있는 node_mcp/ 의 상위 디렉터리(프로젝트 루트)를 사용합니다.
const WORKSPACE = path.resolve(
  process.env.NODE_MCP_WORKSPACE || process.env.MCP_WORKSPACE || path.join(__dirname, '..')
);

const TOOLS = [
  {
    name: 'run_node',
    description:
      'Node.js 코드를 실행하고 stdout/stderr/종료 코드를 반환합니다. ' +
      '코드는 작업 공간 안의 임시 파일로 실행되며, 실행 후 삭제됩니다.',
    inputSchema: {
      type: 'object',
      properties: {
        code: { type: 'string', description: '실행할 JavaScript 코드' },
        timeout: {
          type: 'integer',
          description: '타임아웃(초, 기본 30, 최대 300)',
          default: DEFAULT_TIMEOUT,
        },
        cwd: {
          type: 'string',
          description: '실행 디렉터리 (작업 공간 기준 상대 경로, 선택)',
        },
      },
      required: ['code'],
    },
  },
  {
    name: 'run_node_file',
    description: '작업 공간 안의 JavaScript 파일을 실행하고 stdout/stderr/종료 코드를 반환합니다.',
    inputSchema: {
      type: 'object',
      properties: {
        path: { type: 'string', description: '실행할 파일 경로 (작업 공간 기준 상대 경로)' },
        args: {
          type: 'array',
          items: { type: 'string' },
          description: '스크립트에 전달할 인수 목록 (선택)',
        },
        timeout: {
          type: 'integer',
          description: '타임아웃(초, 기본 30, 최대 300)',
          default: DEFAULT_TIMEOUT,
        },
        cwd: {
          type: 'string',
          description: '실행 디렉터리 (작업 공간 기준 상대 경로, 선택)',
        },
      },
      required: ['path'],
    },
  },
  {
    name: 'get_node_info',
    description: 'Node.js 실행 환경 정보(버전, 실행 파일 경로, 플랫폼, 작업 공간)를 반환합니다.',
    inputSchema: {
      type: 'object',
      properties: {},
    },
  },
  {
    name: 'list_installed_packages',
    description: '작업 공간의 package.json에 선언된 의존성 목록(name@version)을 반환합니다.',
    inputSchema: {
      type: 'object',
      properties: {},
    },
  },
];

const RESOURCES = [
  {
    uri: 'node://info',
    name: 'info',
    description: 'Node.js 실행 환경 정보 (JSON)',
    mimeType: 'application/json',
  },
];

function log(message) {
  process.stderr.write(`[${SERVER_NAME}] ${message}\n`);
}

function textResult(text, { isError = false, structured = null } = {}) {
  const result = {
    content: [{ type: 'text', text }],
    isError,
  };
  if (structured !== null) {
    result.structuredContent = structured;
  }
  return result;
}

function clampTimeout(value) {
  const timeout = Number.parseInt(value, 10);
  if (Number.isNaN(timeout)) return DEFAULT_TIMEOUT;
  return Math.max(1, Math.min(timeout, MAX_TIMEOUT));
}

function isInsideWorkspace(resolved) {
  const rel = path.relative(WORKSPACE, resolved);
  return rel === '' || (!rel.startsWith('..' + path.sep) && !path.isAbsolute(rel));
}

function resolveInsideWorkspace(raw, label) {
  const resolved = path.isAbsolute(raw) ? path.resolve(raw) : path.resolve(WORKSPACE, raw);
  if (!isInsideWorkspace(resolved)) {
    throw new Error(`${label}이(가) 작업 공간 밖에 있습니다: ${raw}`);
  }
  return resolved;
}

function resolveCwd(raw) {
  if (raw === undefined || raw === null || (typeof raw === 'string' && !raw.trim())) {
    return WORKSPACE;
  }
  if (typeof raw !== 'string') {
    throw new Error("'cwd' 문자열 인자가 필요합니다.");
  }
  const resolved = resolveInsideWorkspace(raw, 'cwd');
  let stat;
  try {
    stat = fs.statSync(resolved);
  } catch {
    throw new Error(`cwd 디렉터리가 존재하지 않습니다: ${raw}`);
  }
  if (!stat.isDirectory()) {
    throw new Error(`cwd 디렉터리가 존재하지 않습니다: ${raw}`);
  }
  return resolved;
}

function truncate(text) {
  if (text.length > MAX_OUTPUT_CHARS) {
    return text.slice(0, MAX_OUTPUT_CHARS) + '\n...[출력 잘림]';
  }
  return text;
}

function formatOutput(returncode, stdout, stderr) {
  const parts = [`종료 코드: ${returncode}`];
  if (stdout.trim()) parts.push('--- stdout ---\n' + truncate(stdout.replace(/\s+$/, '')));
  if (stderr.trim()) parts.push('--- stderr ---\n' + truncate(stderr.replace(/\s+$/, '')));
  if (!stdout.trim() && !stderr.trim()) parts.push('(출력 없음)');
  return parts.join('\n');
}

function runProcess(cmd, args, cwd, timeoutSec) {
  return new Promise((resolve) => {
    const child = spawn(cmd, args, {
      cwd,
      env: { ...process.env, NODE_NO_WARNINGS: '1' },
      windowsHide: true,
    });
    let stdout = '';
    let stderr = '';
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      try {
        if (process.platform === 'win32') {
          spawnSync('taskkill', ['/F', '/T', '/PID', String(child.pid)], { stdio: 'ignore' });
        } else {
          child.kill('SIGKILL');
        }
      } catch {
        try { child.kill('SIGKILL'); } catch { /* 무시 */ }
      }
    }, timeoutSec * 1000);

    child.stdout.on('data', (chunk) => { stdout += chunk.toString('utf-8'); });
    child.stderr.on('data', (chunk) => { stderr += chunk.toString('utf-8'); });
    child.on('error', (err) => {
      clearTimeout(timer);
      resolve(`오류: 프로세스를 실행할 수 없습니다: ${err.message}`);
    });
    child.on('close', (code) => {
      clearTimeout(timer);
      if (timedOut) {
        const parts = [`[시간 초과] ${timeoutSec}초 안에 끝나지 않았습니다.`];
        if (stdout.trim()) parts.push('--- stdout ---\n' + truncate(stdout.replace(/\s+$/, '')));
        if (stderr.trim()) parts.push('--- stderr ---\n' + truncate(stderr.replace(/\s+$/, '')));
        resolve(parts.join('\n'));
        return;
      }
      resolve(formatOutput(code === null ? -1 : code, stdout, stderr));
    });
  });
}

function nodeInfo() {
  return {
    executable: process.execPath,
    version: process.version,
    platform: `${os.type()} ${os.release()} ${os.arch()}`,
    arch: os.arch(),
    nodeModuleVersion: process.versions.modules,
    v8Version: process.versions.v8,
    workspace: WORKSPACE,
  };
}

function listPackages() {
  const pkgPath = path.join(WORKSPACE, 'package.json');
  if (!fs.existsSync(pkgPath)) {
    return { lines: [], note: 'package.json이 작업 공간에 없습니다.' };
  }
  let pkg;
  try {
    pkg = JSON.parse(fs.readFileSync(pkgPath, 'utf-8'));
  } catch (err) {
    return { lines: [], note: `package.json 파싱 실패: ${err.message}` };
  }
  const deps = { ...(pkg.dependencies || {}), ...(pkg.devDependencies || {}) };
  const lines = Object.keys(deps)
    .sort((a, b) => a.toLowerCase().localeCompare(b.toLowerCase()))
    .map((name) => `${name}@${deps[name]}`);
  return { lines, note: null };
}

async function callTool(name, args) {
  if (name === 'run_node') {
    const code = args.code;
    if (typeof code !== 'string' || !code.trim()) {
      return textResult("오류: 'code' 문자열 인자가 필요합니다.", { isError: true });
    }
    let cwd;
    try {
      cwd = resolveCwd(args.cwd);
    } catch (err) {
      return textResult(`오류: ${err.message}`, { isError: true });
    }
    const timeout = clampTimeout(args.timeout === undefined ? DEFAULT_TIMEOUT : args.timeout);

    let tmpPath = null;
    try {
      const fd = fs.mkdtempSync(path.join(WORKSPACE, '_mcp_run_'));
      tmpPath = path.join(fd, 'script.js');
      fs.writeFileSync(tmpPath, code, 'utf-8');
      const output = await runProcess(process.execPath, [tmpPath], cwd, timeout);
      return textResult(output);
    } catch (err) {
      return textResult(`오류: ${err.message}`, { isError: true });
    } finally {
      if (tmpPath) {
        try { fs.rmSync(path.dirname(tmpPath), { recursive: true, force: true }); } catch { /* 무시 */ }
      }
    }
  }

  if (name === 'run_node_file') {
    const rawPath = args.path;
    if (typeof rawPath !== 'string' || !rawPath.trim()) {
      return textResult("오류: 'path' 문자열 인자가 필요합니다.", { isError: true });
    }
    let script;
    let cwd;
    try {
      script = resolveInsideWorkspace(rawPath, 'path');
      cwd = resolveCwd(args.cwd);
    } catch (err) {
      return textResult(`오류: ${err.message}`, { isError: true });
    }
    if (!fs.existsSync(script) || !fs.statSync(script).isFile()) {
      return textResult(`오류: 파일이 존재하지 않습니다: ${rawPath}`, { isError: true });
    }
    const scriptArgs = args.args || [];
    if (!Array.isArray(scriptArgs) || !scriptArgs.every((a) => typeof a === 'string')) {
      return textResult("오류: 'args'는 문자열 목록이어야 합니다.", { isError: true });
    }
    const timeout = clampTimeout(args.timeout === undefined ? DEFAULT_TIMEOUT : args.timeout);
    const output = await runProcess(process.execPath, [script, ...scriptArgs], cwd, timeout);
    return textResult(output);
  }

  if (name === 'get_node_info') {
    const info = nodeInfo();
    const lines = [
      `실행 파일: ${info.executable}`,
      `버전: ${info.version}`,
      `플랫폼: ${info.platform}`,
      `아키텍처: ${info.arch}`,
      `V8 버전: ${info.v8Version}`,
      `작업 공간: ${info.workspace}`,
    ];
    return textResult(lines.join('\n'), { structured: info });
  }

  if (name === 'list_installed_packages') {
    const { lines, note } = listPackages();
    const text = note ? note : (lines.length ? truncate(lines.join('\n')) : '(의존성 없음)');
    return textResult(text, { structured: { count: lines.length } });
  }

  return textResult(`오류: 알 수 없는 도구입니다: ${name}`, { isError: true });
}

function readResource(uri) {
  if (uri === 'node://info') {
    return {
      contents: [
        {
          uri,
          mimeType: 'application/json',
          text: JSON.stringify(nodeInfo(), null, 2),
        },
      ],
    };
  }
  throw new KeyError(uri);
}

class KeyError extends Error {}

function handleRequest(method, params) {
  if (method === 'initialize') {
    return {
      protocolVersion: PROTOCOL_VERSION,
      capabilities: {
        tools: {},
        resources: {},
      },
      serverInfo: { name: SERVER_NAME, version: SERVER_VERSION },
    };
  }
  if (method === 'ping') return {};
  if (method === 'tools/list') return { tools: TOOLS };
  if (method === 'tools/call') {
    return callTool(String(params.name || ''), params.arguments || {});
  }
  if (method === 'resources/list') return { resources: RESOURCES };
  if (method === 'resources/read') return readResource(String(params.uri || ''));
  if (method === 'prompts/list') return { prompts: [] };
  throw new KeyError(method);
}

function send(message) {
  process.stdout.write(JSON.stringify(message) + '\n');
}

function sendResult(id, result) {
  send({ jsonrpc: '2.0', id, result });
}

function sendError(id, code, message) {
  send({ jsonrpc: '2.0', id, error: { code, message } });
}

function serve() {
  log(`서버 시작 (protocol=${PROTOCOL_VERSION}, workspace=${WORKSPACE})`);
  const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });

  rl.on('line', async (rawLine) => {
    const line = rawLine.trim();
    if (!line) return;

    let message;
    try {
      message = JSON.parse(line);
    } catch (err) {
      log(`JSON 파싱 실패: ${err.message}`);
      sendError(null, -32700, '파싱 오류');
      return;
    }

    if (!message || typeof message !== 'object' || Array.isArray(message)) {
      sendError(null, -32600, '잘못된 요청');
      return;
    }

    const method = message.method || '';
    const requestId = message.id;
    const params = message.params || {};

    // 알림(notification)은 id가 없으므로 응답하지 않습니다.
    if (requestId === undefined || requestId === null) {
      log(`알림 수신: ${method}`);
      return;
    }

    try {
      const result = await handleRequest(String(method), typeof params === 'object' && !Array.isArray(params) ? params : {});
      sendResult(requestId, result);
    } catch (err) {
      if (err instanceof KeyError) {
        sendError(requestId, -32601, `지원하지 않는 메서드: ${method}`);
      } else {
        log(`처리 오류 (${method}): ${err.message}`);
        sendError(requestId, -32603, `내부 오류: ${err.message}`);
      }
    }
  });

  rl.on('close', () => log('서버 종료 (stdin EOF)'));
}

if (require.main === module) {
  serve();
}
