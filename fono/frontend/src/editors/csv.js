/**
 * CSV parsing and writing.
 *
 * Rules that matter for real files: quoted fields, doubled quotes inside a
 * quoted field, commas and newlines inside quotes, CRLF and LF line endings, a
 * UTF-8 BOM (Excel writes one), and a delimiter guess for `,` `;` and tab.
 *
 * The parser never rewrites what it does not understand: a field keeps its
 * exact text, and serialization quotes only what has to be quoted, so a file
 * with `"Dune, part one"` round-trips byte for byte.
 */

export function detectDelimiter(text) {
  const sample = String(text || '').split('\n').slice(0, 5).join('\n');
  const candidates = [',', ';', '\t'];
  let best = ',';
  let bestCount = -1;
  for (const candidate of candidates) {
    let count = 0;
    let inQuotes = false;
    for (const char of sample) {
      if (char === '"') inQuotes = !inQuotes;
      else if (char === candidate && !inQuotes) count += 1;
    }
    if (count > bestCount) {
      best = candidate;
      bestCount = count;
    }
  }
  return best;
}

export function parseCsv(text, options = {}) {
  let source = String(text == null ? '' : text);
  let hadBom = false;
  if (source.charCodeAt(0) === 0xfeff) {
    hadBom = true;
    source = source.slice(1);
  }
  const delimiter = options.delimiter || detectDelimiter(source);
  const rows = [];
  let row = [];
  let field = '';
  let inQuotes = false;

  for (let i = 0; i < source.length; i += 1) {
    const char = source[i];
    if (inQuotes) {
      if (char === '"') {
        if (source[i + 1] === '"') {
          field += '"';
          i += 1;
        } else {
          inQuotes = false;
        }
      } else {
        field += char;
      }
      continue;
    }
    if (char === '"') {
      inQuotes = true;
      continue;
    }
    if (char === delimiter) {
      row.push(field);
      field = '';
      continue;
    }
    if (char === '\r') {
      if (source[i + 1] === '\n') i += 1;
      row.push(field);
      rows.push(row);
      row = [];
      field = '';
      continue;
    }
    if (char === '\n') {
      row.push(field);
      rows.push(row);
      row = [];
      field = '';
      continue;
    }
    field += char;
  }

  if (field !== '' || row.length) {
    row.push(field);
    rows.push(row);
  }
  // Drop a single trailing empty row produced by a final newline.
  if (rows.length && rows[rows.length - 1].length === 1 && rows[rows.length - 1][0] === '') {
    rows.pop();
  }

  return { rows, delimiter, hadBom };
}

function quoteField(value, delimiter) {
  const text = String(value == null ? '' : value);
  const needsQuotes =
    text.includes('"') ||
    text.includes('\n') ||
    text.includes('\r') ||
    text.includes(delimiter) ||
    /^\s|\s$/.test(text);
  if (!needsQuotes) return text;
  return `"${text.replace(/"/g, '""')}"`;
}

export function serializeCsv(rows, options = {}) {
  const delimiter = options.delimiter || ',';
  const lineEnding = options.lineEnding === 'crlf' ? '\r\n' : '\n';
  const body = rows
    .map((row) => row.map((field) => quoteField(field, delimiter)).join(delimiter))
    .join(lineEnding);
  return options.finalNewline === false ? body : `${body}${lineEnding}`;
}

/** Pad every row to the same width so the table always has a rectangle. */
export function normalizeRows(rows, minColumns = 1) {
  const width = Math.max(minColumns, ...rows.map((row) => row.length), 0);
  return rows.map((row) => {
    const next = row.slice(0, width);
    while (next.length < width) next.push('');
    return next;
  });
}
