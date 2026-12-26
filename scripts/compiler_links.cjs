// What the TypeScript and Solidity compilers say each call runs, as JSON.
//   node scripts/compiler_links.cjs ts <folder>
//   node scripts/compiler_links.cjs sol <folder>   (needs the solc package)
// Each call: where it is, and where the function it runs is written. A call whose
// function the compiler itself cannot name is listed as undecided.
const fs = require("fs");
const path = require("path");
const [, , language, folder] = process.argv;
const root = path.resolve(folder);
const SKIP = new Set(["node_modules", "dist", "build", ".git", "vendor", "out"]);

function files(at, wanted, found = []) {
  for (const item of fs.readdirSync(at, { withFileTypes: true })) {
    const full = path.join(at, item.name);
    if (item.isDirectory()) SKIP.has(item.name) || files(full, wanted, found);
    else if (item.isFile() && wanted.test(item.name)) found.push(full);
  }
  return found;
}

function typescript() {
  const ts = require("../frontend/node_modules/typescript");
  const list = files(root, /\.[cm]?[jt]sx?$/).filter((f) => !/\.d\.[cm]?ts$/.test(f));
  const own = path.join(root, "tsconfig.json");
  const said = fs.existsSync(own)
    ? ts.parseJsonConfigFileContent(ts.readConfigFile(own, ts.sys.readFile).config, ts.sys, root).options
    : {};
  const program = ts.createProgram(list, {
    ...said, allowJs: true, checkJs: false, noEmit: true, skipLibCheck: true,
    jsx: ts.JsxEmit.Preserve, module: ts.ModuleKind.ESNext, types: [],
    moduleResolution: ts.ModuleResolutionKind.Bundler, target: ts.ScriptTarget.ESNext,
    allowImportingTsExtensions: true, composite: false, incremental: false,
  });
  const checker = program.getTypeChecker();
  const inside = new Set(list);
  const calls = [], undecided = [];
  const line = (source, at) => source.getLineAndCharacterOfPosition(at).line + 1;

  /** The function, method or class that a declaration stands for, if it has code. */
  function written(d) {
    if (!d) return;
    if (ts.isConstructorDeclaration(d)) return written(d.parent);
    if (ts.isClassLike(d)) return { d, name: d.name?.text ?? "" };
    if ((ts.isFunctionDeclaration(d) || ts.isMethodDeclaration(d) || ts.isAccessor(d)) && d.body)
      return { d, name: d.name?.getText() ?? "" };
    if (ts.isArrowFunction(d) || ts.isFunctionExpression(d)) {
      let up = d.parent;
      while (ts.isParenthesizedExpression(up) || ts.isAsExpression(up) || ts.isSatisfiesExpression(up) || ts.isCallExpression(up)) up = up.parent;
      if (ts.isVariableDeclaration(up) || ts.isPropertyAssignment(up) || ts.isPropertyDeclaration(up))
        return { d: up, name: up.name.getText() };
      return;
    }
    if (ts.isVariableDeclaration(d) || ts.isPropertyAssignment(d) || ts.isPropertyDeclaration(d)) {
      let value = d.initializer;
      while (value && (ts.isParenthesizedExpression(value) || ts.isAsExpression(value) || ts.isSatisfiesExpression(value))) value = value.expression;
      if (value && (ts.isArrowFunction(value) || ts.isFunctionExpression(value) || ts.isClassLike(value)))
        return { d, name: d.name.getText() };
    }
  }

  function target(node, callee) {
    let symbol = checker.getSymbolAtLocation(ts.isPropertyAccessExpression(callee) ? callee.name : callee);
    if (symbol && symbol.flags & ts.SymbolFlags.Alias) symbol = checker.getAliasedSymbol(symbol);
    const signature = checker.getResolvedSignature(node);
    const options = [signature?.declaration, ...(symbol?.declarations ?? [])];
    // An overload is only a signature: its symbol leads to the one with code.
    const made = signature?.declaration && checker.getSymbolAtLocation(signature.declaration.name ?? signature.declaration);
    options.push(...(made?.declarations ?? []));
    for (const d of options) {
      const found = written(d);
      if (found) return found;
    }
    // Declared inside the project, or a value the compiler gives no type at all.
    const known = options.filter(Boolean);
    return known.length && known.every((d) => !inside.has(d.getSourceFile?.()?.fileName)) ? "outside" : undefined;
  }

  for (const source of program.getSourceFiles()) {
    if (!inside.has(source.fileName)) continue;
    const here = path.relative(root, source.fileName);
    (function walk(node) {
      let callee;
      if (ts.isCallExpression(node) || ts.isNewExpression(node)) callee = node.expression;
      else if (ts.isTaggedTemplateExpression(node)) callee = node.tag;
      else if ((ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) && /^[A-Z]|\./.test(node.tagName.getText())) callee = node.tagName;
      if (callee && callee.kind !== ts.SyntaxKind.SuperKeyword && callee.kind !== ts.SyntaxKind.ImportKeyword) {
        const last = ts.isPropertyAccessExpression(callee) ? callee.name : callee;
        const lines = [...new Set([line(source, node.getStart()), line(source, last.getStart())])];
        const found = target(node, callee);
        if (!found) undecided.push([here, lines]);
        else if (found !== "outside" && inside.has(found.d.getSourceFile().fileName)) {
          const to = found.d.getSourceFile();
          // An overloaded function is one item, wherever its first line is written.
          const all = (found.d.name && checker.getSymbolAtLocation(found.d.name)?.declarations) || [];
          const same = [found.d, ...all.filter((d) => d.getSourceFile() === to && !ts.isInterfaceDeclaration(d))];
          const starts = same.flatMap((d) => [line(to, d.getStart()), line(to, d.name?.getStart() ?? d.getStart())]);
          calls.push([here, lines, path.relative(root, to.fileName), [...new Set(starts)], found.name]);
        }
      }
      ts.forEachChild(node, walk);
    })(source);
  }
  return { calls, undecided, read: list.map((f) => path.relative(root, f)) };
}

function solidity() {
  const solc = require(process.env.SOLC ?? "solc");
  const list = files(root, /\.sol$/);
  const sources = Object.fromEntries(list.map((f) => [path.relative(root, f), { content: fs.readFileSync(f, "utf8") }]));
  // A file that imports something missing here stops the compiler, so it is left out.
  for (let before = -1; before !== Object.keys(sources).length; ) {
    before = Object.keys(sources).length;
    for (const [file, { content }] of Object.entries(sources))
      for (const [, , wanted] of content.matchAll(/^\s*import\s+(.*?from\s+)?["']([^"']+)["']/gms)) {
        const at = wanted.startsWith(".") ? path.join(path.dirname(file), wanted) : wanted;
        if (!sources[at]) { delete sources[file]; break; }
      }
  }
  const out = JSON.parse(solc.compile(JSON.stringify({
    language: "Solidity", sources,
    settings: { outputSelection: { "*": { "": ["ast"] } }, evmVersion: "osaka" },
  }), { import: (p) => sources[p] ?? { error: "not in this project" } }));
  const problems = (out.errors ?? []).filter((e) => e.severity === "error");
  const defined = new Map();
  const each = (node, see) => {
    if (Array.isArray(node)) return node.forEach((n) => each(n, see));
    if (!node || typeof node !== "object") return;
    if (node.nodeType) see(node);
    Object.values(node).forEach((n) => each(n, see));
  };
  const text = Object.fromEntries(Object.entries(sources).map(([p, s]) => [p, Buffer.from(s.content)]));
  const line = (file, src) => text[file].subarray(0, +src.split(":")[0]).toString().split("\n").length;
  for (const [file, { ast }] of Object.entries(out.sources ?? {}))
    each(ast, (n) => { if (/^(Function|Modifier|Contract)Definition$/.test(n.nodeType)) defined.set(n.id, [file, n]); });
  const calls = [], undecided = [];
  const kept = new Map();
  const starts = ([file, d], same) => {
    if (!kept.has(d.id)) kept.set(d.id, same().map(([, one]) => line(file, one.src)).sort((a, b) => a - b));
    return kept.get(d.id);
  };
  for (const [file, { ast }] of Object.entries(out.sources ?? {}))
    each(ast, (n) => {
      let to;
      if (n.nodeType === "FunctionCall" && n.kind === "functionCall") {
        let e = n.expression;
        while (e.nodeType === "FunctionCallOptions") e = e.expression;
        to = e.nodeType === "NewExpression" ? e.typeName.referencedDeclaration ?? e.typeName.pathNode?.referencedDeclaration : e.referencedDeclaration;
        if (to === undefined && e.nodeType !== "NewExpression" && e.nodeType !== "Identifier" && e.nodeType !== "MemberAccess") return;
      } else if (n.nodeType === "ModifierInvocation" && n.kind !== "baseConstructorSpecifier") to = n.modifierName.referencedDeclaration;
      else return;
      const found = defined.get(to);
      if (!found) return;
      const at = [...new Set([line(file, n.src), line(file, (n.expression ?? n).memberLocation && n.expression.memberLocation !== "-1:-1:-1" ? n.expression.memberLocation : n.src)])];
      // Functions of one name in one contract are one item on the map.
      const same = () => [...defined.values()].filter(([f, d]) => f === found[0] && d.scope === found[1].scope && d.name === found[1].name && d.kind === found[1].kind);
      calls.push([file, at, found[0], starts(found, same), found[1].name || found[1].kind]);
    });
  return { calls, undecided, problems: problems.slice(0, 5).map((e) => e.formattedMessage), read: Object.keys(out.sources ?? {}) };
}

process.stdout.write(JSON.stringify({ ts: typescript, sol: solidity }[language]()));
