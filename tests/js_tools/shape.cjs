// Mesure du découpage du code de l'interface (app/static/js), lue par tests/test_code_shape.py :
//  - la longueur de chaque fichier et de chaque fonction (en lignes) ;
//  - les exports qu'aucun autre fichier n'utilise (ils ne devraient pas être exportés, ou sont du code mort).
// Usage : node tests/js_tools/shape.cjs <dossier>   (écrit un JSON sur la sortie)
//
// Sommaire : files, functionName, measure, unusedExports
const fs = require("fs");
const path = require("path");
const acorn = require("acorn");

function files(folder) {
  return fs.readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(folder, entry.name);
    if (entry.isDirectory()) return entry.name === "vendor" ? [] : files(full);
    return entry.name.endsWith(".js") ? [full] : [];
  });
}

// Le nom sous lequel on connaît une fonction : le sien, sinon la variable ou la propriété qui la reçoit.
function functionName(node, parent, source) {
  if (node.id) return node.id.name;
  if (parent && parent.type === "VariableDeclarator") return parent.id.name;
  if (parent && parent.type === "AssignmentExpression") return source.slice(parent.left.start, parent.left.end);
  if (parent && parent.type === "Property") return source.slice(parent.key.start, parent.key.end);
  return null;
}

function measure(file, root) {
  const source = fs.readFileSync(file, "utf8");
  const tree = acorn.parse(source, { ecmaVersion: "latest", sourceType: "module", locations: true });
  const functions = [];
  const visit = (node, parent) => {
    if (/Function/.test(node.type)) {
      const name = functionName(node, parent, source);
      // une petite fonction sans nom (rappel d'un .map…) compte dans celle qui la contient
      if (name) functions.push({ name, lines: node.loc.end.line - node.loc.start.line + 1 });
    }
    for (const value of Object.values(node)) {
      const children = Array.isArray(value) ? value : [value];
      children.forEach((child) => child && typeof child.type === "string" && visit(child, node));
    }
  };
  visit(tree, null);
  return { file: path.relative(root, file), lines: source.split("\n").length, functions, source };
}

function unusedExports(measured) {
  const found = [];
  for (const entry of measured) {
    for (const match of entry.source.matchAll(/^export (?:async )?(?:function|const) (\w+)/gm)) {
      const name = match[1];
      const word = new RegExp(`\\b${name}\\b`);
      if (!measured.some((other) => other !== entry && word.test(other.source)))
        found.push(`${entry.file} : ${name}`);
    }
  }
  return found;
}

const root = process.argv[2];
const measured = files(root).map((file) => measure(file, root));
const report = {
  files: measured.map(({ file, lines, functions }) => ({ file, lines, functions })),
  unused_exports: unusedExports(measured),
};
console.log(JSON.stringify(report));
