'use strict';

const fs = require('node:fs');
const acorn = require('acorn');

// Decode Seroval's data expressions without executing any downloaded JavaScript.
function parseSsr(html) {
  const outputs = [];
  for (const match of html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)) {
    if (!match[1].includes('$_TSR.router=')) continue;
    const ast = acorn.parse(match[1], { ecmaVersion: 'latest' });
    const refs = Object.create(null);
    const warnings = new Set();
    function decode(n) {
      if (!n) return null;
      switch (n.type) {
        case 'Literal': return n.value;
        case 'Identifier':
          if (n.name === 'undefined') return undefined;
          warnings.add(`identifier:${n.name}`); return null;
        case 'UnaryExpression':
          if (n.operator === 'void') return undefined;
          if (n.operator === '!') return !decode(n.argument);
          if (n.operator === '-') return -decode(n.argument);
          if (n.operator === '+') return +decode(n.argument);
          throw Error(`Unsupported unary operator: ${n.operator}`);
        case 'ArrayExpression': return n.elements.map(decode);
        case 'ObjectExpression': {
          const out = Object.create(null);
          for (const p of n.properties) {
            if (p.type !== 'Property' || p.kind !== 'init' || p.method) {
              warnings.add(`property:${p.type}`); continue;
            }
            const key = p.computed ? decode(p.key) : (p.key.name ?? p.key.value);
            if (['__proto__', 'prototype', 'constructor'].includes(String(key))) continue;
            out[key] = decode(p.value);
          }
          return out;
        }
        case 'AssignmentExpression': {
          const left = n.left;
          if (n.operator !== '=' || left.type !== 'MemberExpression' || left.object.name !== '$R' || !left.computed) {
            warnings.add('assignment'); return null;
          }
          const key = decode(left.property);
          refs[key] = decode(n.right);
          return refs[key];
        }
        case 'MemberExpression':
          if (n.object.type === 'Identifier' && n.object.name === '$R' && n.computed) return refs[decode(n.property)];
          warnings.add('member'); return null;
        case 'CallExpression':
        case 'NewExpression':
        case 'ArrowFunctionExpression':
        case 'FunctionExpression':
          warnings.add(`skipped:${n.type}`); return null;
        default: throw Error(`Unsupported data syntax: ${n.type}`);
      }
    }
    for (const statement of ast.body) {
      const expr = statement.expression;
      if (expr?.type !== 'AssignmentExpression' || expr.left?.object?.name !== '$_TSR' || expr.left?.property?.name !== 'router') continue;
      if (expr.right.type !== 'CallExpression' || expr.right.callee.type !== 'ArrowFunctionExpression') throw Error('Unexpected SSR envelope');
      outputs.push({ data: decode(expr.right.callee.body), warnings: [...warnings] });
    }
  }
  if (!outputs.length) throw Error('No TanStack router data found');
  return outputs;
}

function collect(root, predicate) {
  const found = [];
  const seen = new Set();
  function visit(value) {
    if (!value || typeof value !== 'object' || seen.has(value)) return;
    seen.add(value);
    if (predicate(value)) found.push(value);
    for (const child of Object.values(value)) visit(child);
  }
  visit(root);
  return found;
}

module.exports = { parseSsr, collect };
if (require.main === module) {
  const [input, output] = process.argv.slice(2);
  if (!input || !output) throw Error('Usage: node parse_ssr.cjs input.html output.json');
  const data = parseSsr(fs.readFileSync(input, 'utf8'));
  fs.writeFileSync(output, JSON.stringify(data, null, 2));
  console.log(JSON.stringify({ output, warnings: data.map(x => x.warnings) }));
}
